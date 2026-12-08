"""Replay source-backed corrections on specific pending EventTmp rows."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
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
PROPOSAL_FIELDS = set(SCHEDULE_FIELDS) | {
    "address", "primary_image_url", "access_link", "event_category_ref",
    "principal_activity_category_string_id", "sport_string_id", "dance_string_id",
    "music_style_string_id", "artisan_technique_string_id",
}
BASELINE_FIELDS = set(SCHEDULE_FIELDS) | {
    "city_id", "for_place_id", "for_shop_id", "auto_detected_category_id",
    "address", "primary_image_url", "access_link",
}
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


def load_plan(path: Path, environment: str) -> list[dict[str, Any]]:
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("version") != 1 or plan.get("environment") != environment:
        raise ValueError("Format du JSON ou environnement de reprise incompatible.")
    rows = plan.get("events")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Le JSON doit contenir au moins une fiche à reprendre.")

    ids = set()
    for row in rows:
        tmp_id = row.get("tmp_id") if isinstance(row, dict) else None
        if type(tmp_id) is not int or tmp_id <= 0 or tmp_id in ids:
            raise ValueError(f"Identifiant EventTmp absent, invalide ou dupliqué : {tmp_id}")
        ids.add(tmp_id)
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
        for field in ("primary_image_url", "access_link"):
            if field in proposal and not is_web_url(proposal[field]):
                raise ValueError(f"#{tmp_id} contient une URL invalide pour {field}.")
        if not (proposal.keys() & BASELINE_FIELDS) <= expected.keys():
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
    return rows


def same(field: str, actual: Any, expected: Any) -> bool:
    if field.endswith("_hour"):
        return str(actual or "")[:5] == str(expected or "")[:5]
    return str(actual or "") == str(expected or "")


def proposal_applied(event: dict[str, Any], proposal: dict[str, str]) -> bool:
    raw = json.loads(event.get("raw_json") or "{}")
    raw = raw if isinstance(raw, dict) else {}
    return all(
        same(key, event.get(key) if key in BASELINE_FIELDS else raw.get(key), value)
        for key, value in proposal.items()
    )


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

    changed = [
        key for key, expected in row["expected"].items()
        if not same(key, event.get(key), expected)
        and (key not in desired or not same(key, event.get(key), desired[key]))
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
    if str(event.get("content_kind") or "EVENT").upper() == "REPRESENTATION":
        return outcome | {"status": "representation_review"}
    classification = {
        key: value for key, value in proposal.items()
        if key == "event_category_ref" or key.endswith("_string_id")
    }
    application = client.apply(tmp_id, classification, True)
    validation = application.get("validation") or {}
    outcome.update(application=application, status="validated" if validation.get("auto_validated") else "blocked")
    return outcome


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--env", choices=sorted(IZILIFE_ENVS), default="local")
    parser.add_argument("--mode", choices=("review", "apply", "validate"), default="review")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = load_plan(args.plan, args.env)
    token = os.environ.get("IZILIFE_AGENT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("IZILIFE_AGENT_TOKEN non défini.")
    env = IZILIFE_ENVS[args.env]
    client = EventValidatorClient(env["base_url"], token, env["verify_ssl"])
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
