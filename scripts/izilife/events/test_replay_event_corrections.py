import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from replay_event_corrections import apply_correction, load_plan, prepare_plan, same


class EventCorrectionReplayTests(unittest.TestCase):
    def setUp(self):
        self.baseline = {
            "city_id": "1", "for_place_id": None, "for_shop_id": None,
            "auto_detected_category_id": "4", "primary_image_url": None,
            "start_date": "2027-01-03", "start_hour": "20:00",
            "end_date": "2027-01-03", "end_hour": "23:00",
        }
        self.event = {"id": 20, "status": "pending", "source_url": "https://example.com/event", **self.baseline}
        self.proposal = {"primary_image_url": "https://example.com/cover.jpg"}
        self.row = {
            "tmp_id": 20, "source_url": self.event["source_url"], "publish": True,
            "expected": self.baseline, "proposal": self.proposal,
            "evidence": [{"url": "https://example.com/event", "note": "Official poster."}],
        }

    def test_plan_rejects_internal_flags_before_sending_requests(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            payload = {"version": 1, "environment": "prod", "events": [self.row]}
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertEqual(load_plan(path, "prod"), [self.row])
            self.row["proposal"]["_requires_source_schedule_review"] = False
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "champs de proposition inconnus"):
                load_plan(path, "prod")

    def test_explicit_price_matches_bo_decimal_format_and_preserves_unknown_price(self):
        self.assertTrue(same("basic_price", "30.20", "30.2"))
        self.assertFalse(same("basic_price", 0, None))
        self.assertFalse(same("basic_price", "Payant", "0"))

    def test_prepare_reads_current_pending_rows_and_requires_explicit_selection(self):
        client = Mock()
        client.candidates.return_value = [
            self.event | {"start_hour": "21:00", "validation_blockers": ["categorie"]},
            self.event | {"id": 22, "source_url": "https://example.com/new"},
            self.event | {"id": 23},
        ]
        previous = {"tmp_id": 20, "source_url": self.event["source_url"], "status": "enriched"}
        report = {"environment": "prod", "events": [
            previous, previous | {"tmp_id": 21}, previous | {"tmp_id": 22},
            previous | {"tmp_id": 23, "status": "sport_match_review"},
        ]}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "rapport.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            plan = prepare_plan(path, "prod", client)
            self.assertEqual([row["reason"] for row in plan["skipped"]],
                             ["not_pending", "source_changed", "sport_match_review"])
            draft, = plan["events"]
            self.assertEqual(draft["expected"]["start_hour"], "21:00")
            self.assertEqual(draft["review_context"]["blockers"], ["categorie"])
            self.assertFalse(draft["publish"])
            client.apply.assert_not_called()
            client.resolve_location.assert_not_called()

            path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "aucune fiche sélectionnée"):
                load_plan(path, "prod")
            untouched = draft | {"tmp_id": 25}
            draft.update(selected=True, proposal=self.proposal, evidence=self.row["evidence"])
            plan["events"].append(untouched)
            path.write_text(json.dumps(plan), encoding="utf-8")
            self.assertEqual(load_plan(path, "prod"), [draft])

    def test_review_and_changed_baseline_never_write(self):
        client = Mock()
        client.resolve_location.return_value = {"event": self.event, "publication_blockers": ["facebook_cover_missing"]}
        client.candidates.return_value = [self.event]
        self.assertEqual(apply_correction(client, self.row, "review")["status"], "proposed")
        client.candidates.return_value = [{**self.event, "start_hour": "21:00"}]
        result = apply_correction(client, self.row, "validate")
        self.assertEqual(result, {"status": "baseline_changed", "fields": ["start_hour"]})
        client.apply.assert_not_called()

    def test_written_proposal_is_verified_before_publication(self):
        client = Mock()
        corrected = {**self.event, **self.proposal}
        client.resolve_location.side_effect = [
            {"event": self.event, "publication_blockers": ["facebook_cover_missing"]},
            {"event": corrected, "blockers": [], "publication_blockers": []},
        ]
        client.candidates.side_effect = [[self.event], [corrected]]
        client.apply.side_effect = [{}, {"validation": {"auto_validated": True, "local_event_id": 84}}]
        result = apply_correction(client, self.row, "validate")
        self.assertEqual(result["status"], "validated")
        self.assertEqual(client.apply.call_args_list[0].args, (20, self.proposal, False))
        self.assertEqual(client.apply.call_args_list[1].args, (20, {}, True))

    def test_selected_classification_stops_if_the_bo_activity_changed(self):
        client = Mock()
        revised = self.event | {"raw_json": json.dumps({"principal_activity_category_string_id": "danse"})}
        client.resolve_location.return_value = {"event": revised}
        client.candidates.return_value = [revised]
        row = self.row | {
            "expected": self.baseline | {"principal_activity_category_string_id": None},
            "proposal": {"principal_activity_category_string_id": "musique"},
        }
        self.assertEqual(apply_correction(client, row, "validate"), {
            "status": "baseline_changed", "fields": ["principal_activity_category_string_id"],
        })
        client.apply.assert_not_called()

    def test_retry_skips_reapplying_an_existing_cover_and_respects_blockers(self):
        client = Mock()
        corrected = {**self.event, **self.proposal}
        client.resolve_location.return_value = {
            "event": corrected, "blockers": ["horaires_source_a_reverifier"], "publication_blockers": [],
        }
        client.candidates.return_value = [corrected]
        self.assertEqual(apply_correction(client, self.row, "validate")["status"], "enriched")
        client.apply.assert_not_called()

    def test_publication_resubmits_the_reviewed_category_when_an_old_alias_exists(self):
        client = Mock()
        classification = {"event_category_ref": "music-live", "principal_activity_category_string_id": "musique"}
        revised = {
            **self.event, "auto_detected_category_id": "73",
            "raw_json": json.dumps({"event_category_string_id": "fete-et-musique", **classification}),
        }
        client.resolve_location.return_value = {"event": revised, "blockers": [], "publication_blockers": []}
        client.candidates.return_value = [revised]
        client.apply.return_value = {"validation": {"auto_validated": True, "local_event_id": 84}}
        row = {**self.row, "proposal": classification}
        self.assertEqual(apply_correction(client, row, "validate")["status"], "validated")
        client.apply.assert_called_once_with(20, classification, True)

    def test_schedule_review_is_submitted_even_if_the_times_were_already_copied(self):
        client = Mock()
        client.resolve_location.return_value = {"event": self.event, "blockers": [], "publication_blockers": []}
        client.candidates.return_value = [self.event]
        schedule = {key: value for key, value in self.baseline.items() if key.endswith(("_date", "_hour"))}
        proof = {"source_url": "https://example.com/programme", "note": "La salle confirme cette séance."}
        row = {**self.row, "proposal": schedule, "schedule_review": proof, "publish": False}
        self.assertEqual(apply_correction(client, row, "apply")["status"], "enriched")
        client.apply.assert_called_once_with(
            20, schedule, False, schedule_review={**proof, "event_source_url": self.event["source_url"]},
        )
