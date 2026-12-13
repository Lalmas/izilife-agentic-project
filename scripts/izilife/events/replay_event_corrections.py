"""Replay source-backed corrections on specific pending EventTmp rows."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from validate_event_tmp import (
    EventValidatorClient,
    IZILIFE_ENVS,
    local_agent_workspace_root,
    progress_checkpoint,
)


SCHEDULE_FIELDS = ("start_date", "start_hour", "end_date", "end_hour")
CLASSIFICATION_FIELDS = {
    "event_category_ref",
    "principal_activity_category_string_id", "sport_string_id", "dance_string_id",
    "music_style_string_id", "artisan_technique_string_id",
}
PROPOSAL_FIELDS = set(SCHEDULE_FIELDS) | CLASSIFICATION_FIELDS | {
    "title", "description", "address", "primary_image_url", "access_link",
    "basic_price", "access_type_string_id",
}
BASELINE_FIELDS = PROPOSAL_FIELDS | {"city_id", "for_place_id", "for_shop_id", "auto_detected_category_id"}
REQUIRED_BASELINE = set(SCHEDULE_FIELDS) | {
    "city_id", "for_place_id", "for_shop_id", "auto_detected_category_id",
}


def is_web_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        return url.scheme in {"http", "https"} and bool(url.hostname) and url.username is None
    except ValueError:
        return False


def event_values(event: dict[str, Any]) -> dict[str, Any]:
    raw = json.loads(event.get("raw_json") or "{}")
    raw = raw if isinstance(raw, dict) else {}
    return {**event, **{key: raw.get(key) for key in CLASSIFICATION_FIELDS}}


def prepare_plan(path: Path, environment: str, client: EventValidatorClient) -> dict[str, Any]:
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(report, dict) or report.get("environment") != environment:
        raise ValueError("L'environnement du rapport doit correspondre à --env.")
    rows = report.get("events")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Le rapport du validateur doit contenir au moins une fiche.")
    ids = set()
    for row in rows:
        tmp_id = row.get("tmp_id") if isinstance(row, dict) else None
        if type(tmp_id) is not int or tmp_id <= 0 or tmp_id in ids or "source_url" not in row:
            raise ValueError(f"Fiche invalide ou dupliquée dans le rapport : {tmp_id}")
        ids.add(tmp_id)

    pending = client.candidates(None, 2000, include_representations=True)
    pending_by_id = {int(event["id"]): event for event in pending}
    plan: dict[str, Any] = {"version": 1, "environment": environment, "events": [], "skipped": []}
    for row in rows:
        tmp_id = row["tmp_id"]
        event = pending_by_id.get(tmp_id)
        reason = None
        if row.get("sport_match") or row.get("status") == "sport_match_review":
            reason = "sport_match_review"
        elif not is_web_url(row["source_url"]):
            reason = "source_url_unavailable"
        else:
            if event is None and len(pending) >= 2000:
                matches = client.candidates(None, 1, tmp_id, include_representations=True)
                event = matches[0] if matches else None
            if event is None:
                reason = "not_pending"
            elif event.get("source_url") != row["source_url"]:
                reason = "source_changed"
        if reason:
            plan["skipped"].append({"tmp_id": tmp_id, "reason": reason})
            continue

        validation = (row.get("application") or {}).get("validation") or {}
        values = event_values(event)
        plan["events"].append({
            "tmp_id": tmp_id,
            "source_url": event["source_url"],
            "expected": {key: values.get(key) for key in sorted(BASELINE_FIELDS)},
            "review_context": {
                "title": event.get("title"), "description": event.get("description"),
                "content_kind": event.get("content_kind"), "place": event.get("place"),
                "location_text": event.get("location_text"),
                "city": event.get("resolved_city_string_id") or event.get("city_string_id"),
                "blockers": event.get("validation_blockers") or [],
                "publication_blockers": row.get("publication_blockers") or [],
                "previous_validation_reason": validation.get("reason"),
            },
            "selected": False, "publish": False, "evidence": [], "proposal": {},
        })
    return plan


def load_plan(path: Path, environment: str) -> list[dict[str, Any]]:
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("version") != 1 or plan.get("environment") != environment:
        raise ValueError("Format du JSON ou environnement de reprise incompatible.")
    rows = plan.get("events")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Le JSON doit contenir au moins une fiche à reprendre.")

    ids = set()
    selected_rows = []
    for row in rows:
        tmp_id = row.get("tmp_id") if isinstance(row, dict) else None
        if type(tmp_id) is not int or tmp_id <= 0 or tmp_id in ids:
            raise ValueError(f"Identifiant EventTmp absent, invalide ou dupliqué : {tmp_id}")
        ids.add(tmp_id)
        selected = row.get("selected", True)
        if not isinstance(selected, bool):
            raise ValueError(f"#{tmp_id} nécessite un booléen pour selected.")
        if not selected:
            continue
        if not is_web_url(row.get("source_url")) or not isinstance(row.get("publish"), bool):
            raise ValueError(f"#{tmp_id} nécessite une URL source et un choix de publication explicite.")
        expected = row.get("expected")
        if not isinstance(expected, dict) or not REQUIRED_BASELINE <= expected.keys() <= BASELINE_FIELDS:
            raise ValueError(f"#{tmp_id} nécessite un état de départ complet.")
        if any(value is not None and type(value) not in {str, int} for value in expected.values()):
            raise ValueError(f"#{tmp_id} contient une valeur d'état de départ invalide.")
        evidence = row.get("evidence")
        if (not isinstance(evidence, list) or not evidence
                or not all(isinstance(item, dict) and is_web_url(item.get("url"))
                           and isinstance(item.get("note"), str) and item["note"].strip() for item in evidence)):
            raise ValueError(f"#{tmp_id} nécessite au moins une preuve sourcée.")

        proposal = row.get("proposal", {})
        if not isinstance(proposal, dict) or not proposal.keys() <= PROPOSAL_FIELDS:
            raise ValueError(f"#{tmp_id} contient des champs de proposition inconnus.")
        if any(not isinstance(value, str) or not value.strip() for value in proposal.values()):
            raise ValueError(f"#{tmp_id} contient une valeur de proposition vide ou invalide.")
        if "basic_price" in proposal and not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", proposal["basic_price"]):
            raise ValueError(f"#{tmp_id} nécessite un prix décimal positif ou nul.")
        for field in ("primary_image_url", "access_link"):
            if field in proposal and not is_web_url(proposal[field]):
                raise ValueError(f"#{tmp_id} contient une URL invalide pour {field}.")
        if not (proposal.keys() - CLASSIFICATION_FIELDS) <= expected.keys():
            raise ValueError(f"#{tmp_id} nécessite une valeur de départ pour les champs modifiés.")
        if proposal.keys() & set(SCHEDULE_FIELDS):
            proposed_schedule = expected | proposal
            start = datetime.fromisoformat(f"{proposed_schedule['start_date']}T{proposed_schedule['start_hour']}")
            end = datetime.fromisoformat(f"{proposed_schedule['end_date']}T{proposed_schedule['end_hour']}")
            if end <= start:
                raise ValueError(f"#{tmp_id} présente une fin antérieure ou égale au début.")
        schedule_review = row.get("schedule_review")
        if schedule_review is not None and (
            not isinstance(schedule_review, dict) or set(schedule_review) != {"source_url", "note"}
            or not is_web_url(schedule_review["source_url"])
            or not isinstance(schedule_review["note"], str) or not schedule_review["note"].strip()
            or not set(SCHEDULE_FIELDS) <= proposal.keys()
        ):
            raise ValueError(f"#{tmp_id} nécessite la preuve et les quatre champs d'une seule séance.")

        location = row.get("location")
        if location is not None and (
            not isinstance(location, dict) or location.get("type") not in {"PLACE", "SHOP"}
            or not isinstance(location.get("string_id"), str) or not location["string_id"].strip()
            or type(location.get("id")) is not int or location["id"] <= 0
            or type(location.get("city_id")) is not int or location["city_id"] <= 0
        ):
            raise ValueError(f"#{tmp_id} contient un rattachement invalide.")
        if not proposal and not location:
            raise ValueError(f"#{tmp_id} ne contient aucune correction.")
        selected_rows.append(row)
    if not selected_rows:
        raise ValueError("Le plan ne contient aucune fiche sélectionnée à reprendre.")
    return selected_rows


def load_rejection_plan(path: Path, environment: str) -> list[dict[str, Any]]:
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("version") != 1 or plan.get("environment") != environment:
        raise ValueError("Format du JSON ou environnement de rejet incompatible.")
    rows = plan.get("events")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Le JSON doit contenir au moins une fiche à rejeter.")
    targets = {}
    for row in rows:
        tmp_id = row.get("tmp_id") if isinstance(row, dict) else None
        url = row.get("source_url") if isinstance(row, dict) else None
        if (type(tmp_id) is not int or tmp_id <= 0 or tmp_id in targets or "source_url" not in row
                or (url is not None and not isinstance(url, str))):
            raise ValueError(f"Chaque fiche à rejeter nécessite un identifiant unique et sa valeur source_url exacte : {tmp_id}")
        targets[tmp_id] = url
    return [{"tmp_id": tmp_id, "source_url": url} for tmp_id, url in targets.items()]


def same(field: str, actual: Any, expected: Any) -> bool:
    if field.endswith("_hour"):
        return str(actual or "")[:5] == str(expected or "")[:5]
    if field == "basic_price":
        if actual in (None, "") or expected in (None, ""):
            return actual in (None, "") and expected in (None, "")
        try:
            return Decimal(str(actual)) == Decimal(str(expected))
        except InvalidOperation:
            pass
    return str(actual or "") == str(expected or "")


def proposal_applied(event: dict[str, Any], proposal: dict[str, str]) -> bool:
    values = event_values(event)
    return all(same(key, values.get(key), value) for key, value in proposal.items())


def apply_correction(client: EventValidatorClient, row: dict[str, Any], mode: str) -> dict[str, Any]:
    tmp_id = row["tmp_id"]
    first = client.resolve_location(tmp_id, dry_run=True, check_sport_match=True)
    if first.get("sport_match"):
        return {"status": "sport_match_review", "sport_match": first["sport_match"]}
    event = (first.get("resolution") or {}).get("event") or first.get("event") or {}
    if event.get("source_url") != row["source_url"]:
        return {"status": "source_changed"}
    if event.get("status") != "pending":
        return {"status": "already_validated" if event.get("status") == "validated" else "not_pending"}
    pending = client.candidates(None, 1, tmp_id, include_representations=True)
    if not pending or pending[0].get("source_url") != row["source_url"]:
        return {"status": "pending_state_changed"}
    event = pending[0]

    proposal = row.get("proposal", {})
    location = row.get("location")
    desired = dict(proposal)
    if location:
        field = "for_place_id" if location["type"] == "PLACE" else "for_shop_id"
        other_field = "for_shop_id" if field == "for_place_id" else "for_place_id"
        if event.get(other_field) not in (0, "0", None, ""):
            return {"status": "location_type_conflict"}
        desired.update({field: location["id"], "city_id": location["city_id"]})

    current = event_values(event)
    changed = [
        key for key, expected in row["expected"].items()
        if not same(key, current.get(key), expected)
        and (key not in desired or not same(key, current.get(key), desired[key]))
    ]
    if "auto_detected_category_id" in changed and "event_category_ref" in proposal:
        if proposal_applied(event, {"event_category_ref": proposal["event_category_ref"]}):
            changed.remove("auto_detected_category_id")
    if changed:
        return {"status": "baseline_changed", "fields": changed}

    planned = first
    if location:
        planned = client.resolve_location(tmp_id, location["type"], location["string_id"], dry_run=True)
        candidate = (planned.get("resolution") or {}).get("candidate") or {}
        if not (
            same(field, candidate.get("id"), location["id"])
            and same("city_id", candidate.get("city_id"), location["city_id"])
        ):
            return {"status": "location_changed"}
    blockers_before = planned.get("blockers", [])
    publication_before = planned.get("publication_blockers", [])
    if mode == "review":
        return {
            "status": "proposed", "blockers": blockers_before,
            "publication_blockers": publication_before, "proposal": proposal,
        }

    if location and not all(same(key, event.get(key), desired[key]) for key in (field, "city_id")):
        applied = client.resolve_location(tmp_id, location["type"], location["string_id"])
        updated = applied.get("event") or {}
        if not all(same(key, updated.get(key), desired[key]) for key in (field, "city_id")):
            return {"status": "location_not_confirmed", "blockers": applied.get("blockers", [])}
    schedule_review = row.get("schedule_review")
    if schedule_review is not None:
        client.apply(tmp_id, proposal, False, schedule_review={
            **schedule_review, "event_source_url": row["source_url"],
        })
    elif proposal and not proposal_applied(event, proposal):
        client.apply(tmp_id, proposal, False)

    result = client.resolve_location(tmp_id, dry_run=True)
    blockers = result.get("blockers", [])
    publication_blockers = result.get("publication_blockers")
    outcome = {"status": "enriched", "blockers": blockers, "publication_blockers": publication_blockers}
    if mode != "validate" or not row["publish"] or blockers or publication_blockers != []:
        return outcome
    pending = client.candidates(None, 1, tmp_id, include_representations=True)
    if not pending or pending[0].get("source_url") != row["source_url"]:
        return outcome | {"status": "state_changed"}
    event = pending[0]
    required = {key: value for key, value in proposal.items() if key != "address"}
    if not proposal_applied(event, required):
        return outcome | {"status": "proposal_not_confirmed"}
    if location and not all(same(key, event.get(key), desired[key]) for key in (field, "city_id")):
        return outcome | {"status": "location_not_confirmed"}
    if "address" in proposal and not location and not same("city_id", event.get("city_id"), row["expected"]["city_id"]):
        return outcome | {"status": "location_city_changed"}
    if str(event.get("content_kind") or "EVENT").upper() == "REPRESENTATION":
        return outcome | {"status": "representation_review"}
    classification = {key: value for key, value in proposal.items() if key in CLASSIFICATION_FIELDS}
    application = client.apply(tmp_id, classification, True)
    validation = application.get("validation") or {}
    if validation.get("existing_event"):
        status = "already_validated"
    elif validation.get("reason") == "edition_a_rapprocher":
        status = "edition_review"
    else:
        status = "validated" if validation.get("auto_validated") else "blocked"
    outcome.update(application=application, status=status)
    return outcome


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--env", choices=sorted(IZILIFE_ENVS), default="local")
    parser.add_argument("--mode", choices=("prepare", "review", "apply", "validate", "reject-review", "reject"), default="review")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rejecting = args.mode in ("reject-review", "reject")
    preparing = args.mode == "prepare"
    if preparing and (args.output is None or args.output.resolve() == args.plan.resolve()):
        parser.error("--mode prepare nécessite un --output distinct du rapport source")
    if not preparing:
        rows = load_rejection_plan(args.plan, args.env) if rejecting else load_plan(args.plan, args.env)
    token = os.environ.get("IZILIFE_AGENT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("IZILIFE_AGENT_TOKEN non défini.")
    env = IZILIFE_ENVS[args.env]
    client = EventValidatorClient(env["base_url"], token, env["verify_ssl"])
    if preparing:
        plan = prepare_plan(args.plan, args.env, client)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"plan": str(args.output), "events": len(plan["events"]), "skipped": len(plan["skipped"])}, ensure_ascii=False))
        return 0
    if rejecting:
        result = client.reject(rows, dry_run=args.mode == "reject-review")
        rendered = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        accepted = {"already_rejected", "would_reject" if args.mode == "reject-review" else "rejected"}
        return int(any(row["outcome"] not in accepted for row in result["events"]))
    output = args.output or (
        local_agent_workspace_root(args.env) / "reports" /
        f"event_recovery_{datetime.now():%Y%m%d_%H%M%S}.json"
    )
    report: dict[str, Any] = {"environment": args.env, "mode": args.mode, "events": []}
    for number, row in enumerate(rows, 1):
        try:
            outcome = apply_correction(client, row, args.mode)
        except Exception as exc:
            outcome = {"status": "error", "error": str(exc)}
        entry = {"tmp_id": row["tmp_id"], **outcome}
        report["events"].append(entry)
        progress_checkpoint(report, output, number, len(rows), interval=1)
        print(json.dumps(entry, ensure_ascii=False), flush=True)
    progress_checkpoint(report, output, len(rows), len(rows), complete=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(any(row["status"] == "error" for row in report["events"]))


if __name__ == "__main__":
    raise SystemExit(main())
