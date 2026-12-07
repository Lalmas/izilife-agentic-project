import argparse
import unittest
from unittest.mock import Mock, patch

from validate_event_tmp import (
    AI_SOLVABLE_BLOCKERS,
    DEFAULT_CANDIDATE_LIMIT,
    apply_time_fallbacks,
    blocking_doubts,
    clean_html,
    main,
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

    def test_clean_html_removes_scripts_and_tags(self):
        self.assertEqual(clean_html('<h1>Concert</h1><script>bad()</script><p>20 h</p>'), 'Concert 20 h')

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


if __name__ == '__main__':
    unittest.main()
