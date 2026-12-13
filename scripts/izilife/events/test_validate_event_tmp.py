import argparse
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from validate_event_tmp import (
    AI_SOLVABLE_BLOCKERS,
    DEFAULT_CANDIDATE_LIMIT,
    apply_time_fallbacks,
    blocking_doubts,
    clean_html,
    main,
    progress_checkpoint,
    run,
)


class EventValidatorTests(unittest.TestCase):
    def test_contextual_end_fallback_and_overnight_date(self):
        proposal = apply_time_fallbacks(
            {"start_date": "2026-11-14", "start_hour": "20:00", "title": "Soirée blind test"},
            {}, ["heure_fin"],
        )
        self.assertEqual("02:00", proposal["end_hour"])
        self.assertEqual("2026-11-15", proposal["end_date"])

    def test_daytime_end_fallback_is_not_end_of_day(self):
        proposal = apply_time_fallbacks(
            {"start_date": "2026-11-14", "start_hour": "10:00", "title": "Visite guidée"},
            {}, ["heure_fin"],
        )
        self.assertEqual("18:00", proposal["end_hour"])

    def test_schedule_fallback_does_not_invent_a_start(self):
        self.assertEqual({}, apply_time_fallbacks(
            {"start_date": "2027-01-03", "title": "Concert"},
            {}, ["heure_debut", "heure_fin", "date_fin"],
        ))

    def test_legacy_schedule_flag_preserves_non_temporal_proposals_only(self):
        self.assertEqual({"event_category_ref": "concert"}, apply_time_fallbacks(
            {"start_date": "2027-01-03", "start_hour": "20:00"},
            {"start_hour": "18:00", "end_hour": "22:30", "event_category_ref": "concert"},
            ["horaires_source_a_reverifier", "heure_fin", "categorie"],
        ))

    def test_published_overnight_times_supply_the_missing_end_date(self):
        proposal = apply_time_fallbacks(
            {"start_date": "2027-01-03", "start_hour": "23:59:00", "end_hour": "06:00:00"},
            {}, ["date_fin"],
        )
        self.assertEqual("2027-01-04", proposal["end_date"])
        self.assertNotIn("end_hour", proposal)

    def test_estimated_end_respects_the_published_end_day(self):
        proposal = apply_time_fallbacks(
            {"start_date": "2027-01-03", "start_hour": "20:00",
             "end_date": "2027-01-03", "title": "Soirée blind test"},
            {}, ["heure_fin"],
        )
        self.assertEqual("23:59", proposal["end_hour"])
        self.assertNotIn("end_date", proposal)

    def test_clean_html_removes_scripts_and_tags(self):
        self.assertEqual(clean_html('<h1>Concert</h1><script>bad()</script><p>20 h</p>'), 'Concert 20 h')

    def test_programmatic_run_can_omit_the_checkpoint_file(self):
        progress_checkpoint({"events": []}, None, 1, 1, complete=True)

    def test_checkpoint_retries_a_transient_windows_file_lock(self):
        locked = PermissionError("Accès refusé")
        locked.winerror = 5
        replace = Path.replace
        with TemporaryDirectory() as directory:
            output = Path(directory) / "result.json"
            checkpoint = output.with_suffix(".checkpoint.json")
            checkpoint.write_text("{}", encoding="utf-8")
            with patch.object(Path, "replace", autospec=True) as mocked_replace:
                def replace_after_lock(source, target):
                    if mocked_replace.call_count == 1:
                        raise locked
                    return replace(source, target)

                mocked_replace.side_effect = replace_after_lock
                with patch("validate_event_tmp.sleep"):
                    progress_checkpoint({"events": []}, output, 0, 0, complete=True)
            self.assertTrue(json.loads(checkpoint.read_text(encoding="utf-8"))["progress"]["complete"])

    def test_activity_blocker_is_analyzable_and_respects_doubts(self):
        blocker = "categorie_activite_principale_obligatoire"
        activity_doubt = {"field": "principal_activity_category_string_id", "reason": "Sujet ambigu"}
        organizer_doubt = {"field": "organizer", "reason": "Organisateur inconnu"}
        self.assertIn(blocker, AI_SOLVABLE_BLOCKERS)
        self.assertEqual(blocking_doubts([activity_doubt, organizer_doubt], [blocker]), [activity_doubt])
        category_doubt = {"field": "event_category_ref", "reason": "Format ambigu"}
        self.assertEqual(blocking_doubts([category_doubt], ["categorie"]), [category_doubt])

    def test_review_reports_publication_blockers_without_applying(self):
        args = argparse.Namespace(
            env="local", mode="review", browser_fallback=False, reuse_report=None,
            city_id=None, limit=10, tmp_id=None, from_date=None,
            include_representations=True, source_domain=[], list_only=False, output=None,
        )
        client = Mock()
        client.candidates.return_value = [{"id": 1, "title": "Concert"}, {"id": 2, "title": "Atelier"}]
        client.resolve_location.side_effect = [
            {"blockers": [], "publication_blockers": ["lieu", "facebook_cover_missing"]},
            {"blockers": []},  # compatibility with the deployed API before the new field
        ]
        with patch.dict("os.environ", {"IZILIFE_AGENT_TOKEN": "test"}), \
                patch("validate_event_tmp.EventValidatorClient", return_value=client), \
                patch("validate_event_tmp.progress_checkpoint"):
            result = run(args)["events"]

        self.assertEqual(result[0]["status"], "publication_blocked")
        self.assertEqual(result[0]["publication_blockers"], ["lieu", "facebook_cover_missing"])
        self.assertEqual(result[1]["status"], "ready_without_ai")
        client.apply.assert_not_called()
        client.analyze.assert_not_called()

    def test_default_run_requests_the_full_backend_batch(self):
        captured = {}

        def fake_run(args: argparse.Namespace):
            captured['limit'] = args.limit
            captured['include_representations'] = args.include_representations
            return {'events': []}

        with patch('validate_event_tmp.run', side_effect=fake_run), \
                patch('validate_event_tmp.Path.write_text'), \
                patch('validate_event_tmp.Path.mkdir'), \
                patch('validate_event_tmp.sys.argv', ['validate_event_tmp.py']):
            self.assertEqual(main(), 0)

        self.assertEqual(captured['limit'], DEFAULT_CANDIDATE_LIMIT)
        self.assertTrue(captured['include_representations'])

    def test_validate_reports_the_location_rejection_returned_by_the_bo(self):
        args = argparse.Namespace(
            env="local", mode="validate", browser_fallback=False, reuse_report=None,
            city_id=None, limit=10, tmp_id=None, from_date=None,
            include_representations=True, source_domain=[], list_only=False, output=None,
        )
        client = Mock()
        client.candidates.return_value = [{"id": 1, "title": "Concert"}]
        client.resolve_location.return_value = {"blockers": []}
        client.apply.return_value = {"validation": {"auto_validated": False, "reason": "missing_required:lieu"}}
        with patch.dict("os.environ", {"IZILIFE_AGENT_TOKEN": "test"}), \
                patch("validate_event_tmp.EventValidatorClient", return_value=client), \
                patch("validate_event_tmp.progress_checkpoint"):
            result = run(args)["events"][0]

        self.assertEqual(result["status"], "publication_blocked")
        self.assertEqual(result["publication_blockers"], ["lieu"])
        client.apply.assert_called_once_with(1, {}, True)
        client.analyze.assert_not_called()

    def test_sports_match_keeps_the_scraped_image_for_review_without_publishing(self):
        args = argparse.Namespace(
            env="local", mode="validate", browser_fallback=False, reuse_report=None,
            city_id=None, limit=10, tmp_id=None, from_date=None,
            include_representations=True, source_domain=[], list_only=False, output=None,
        )
        client = Mock()
        client.candidates.return_value = [{"id": 5028, "title": "Football : LOSC – Paris FC"}]
        sport_match = {
            "status": "matched", "match": {"string_id": "losc-paris-fc"},
            "image_candidate_url": "https://example.com/image.jpg",
        }
        client.resolve_location.return_value = {"sport_match": sport_match}
        with patch.dict("os.environ", {"IZILIFE_AGENT_TOKEN": "test"}), \
                patch("validate_event_tmp.EventValidatorClient", return_value=client), \
                patch("validate_event_tmp.progress_checkpoint"):
            result = run(args)["events"]

        self.assertEqual(result[0]["status"], "sport_match_review")
        self.assertEqual(result[0]["sport_match"], sport_match)
        client.resolve_location.assert_called_once_with(5028, dry_run=False, check_sport_match=True)
        client.apply.assert_not_called()
        client.analyze.assert_not_called()


if __name__ == '__main__':
    unittest.main()
