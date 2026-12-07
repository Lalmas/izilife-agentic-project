import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import openpyxl

import ingest_manual_curate as curate
from izilife import instagram_public


POST = 'https://www.instagram.com/p/Example/'
CDN = 'https://media.cdninstagram.com/'
JPEG = b'\xff\xd8\xff\xe0image\xff\xd9'


def image(name):
    return {'__typename': 'GraphImage', 'display_url': CDN + name}


def embed_html():
    post = {
        'shortcode': 'Example',
        '__typename': 'GraphSidecar',
        'edge_sidecar_to_children': {'count': 3, 'edges': [
            {'node': image('one.jpg')},
            {'node': {'__typename': 'GraphVideo', 'display_url': CDN + 'poster.jpg'}},
            {'node': image('three.jpg')},
        ]},
        'edge_media_to_caption': {'edges': [{'node': {'text': 'Les horaires du flyer'}}]},
    }
    return '<script>start(' + json.dumps({'contextJSON': json.dumps({
        'recommended': {'shortcode': 'Other', **image('wrong.jpg')},
        'gql_data': {'shortcode_media': post},
    })}) + ');</script>'


class InstagramPublicCollectionTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)

    def test_public_embed_recovers_mixed_carousel_when_html_is_missing(self):
        def fetch(_session, url, **_kwargs):
            if url == POST:
                raise RuntimeError('HTTP 429')
            if url == POST + 'embed/captioned/':
                return embed_html().encode()
            self.assertIn(url, {CDN + 'one.jpg', CDN + 'three.jpg'})
            return JPEG

        with patch.object(instagram_public, '_get_bytes', side_effect=fetch) as get:
            paths, caption = instagram_public.collect_public_images(POST, self.folder, browser_html='<html></html>')
        self.assertEqual(['ig_Example_1.jpg', None, 'ig_Example_3.jpg'], [p.name if p else None for p in paths])
        self.assertEqual('Les horaires du flyer', caption)
        self.assertEqual(4, get.call_count)
        self.assertTrue(all(path.read_bytes() == JPEG for path in paths if path))

    def test_only_requested_position_is_downloaded(self):
        with patch.object(instagram_public, '_get_bytes', return_value=JPEG) as get:
            paths, _ = instagram_public.collect_public_images(
                POST, self.folder, browser_html=embed_html(), positions={3},
            )
        self.assertEqual([None, None, 'ig_Example_3.jpg'], [p.name if p else None for p in paths])
        get.assert_called_once()
        self.assertEqual(CDN + 'three.jpg', get.call_args.args[1])

    def test_metadata_without_ordered_media_is_not_a_post(self):
        partial = embed_html().replace(r'\"count\": 3', r'\"count\": 4')
        for html in [partial, '<meta property="og:image" content="' + CDN + 'thumbnail.jpg">']:
            with self.assertRaises(ValueError):
                instagram_public.parse_public_post(html, 'Example')

    def test_html_or_video_bytes_are_not_accepted_as_images(self):
        with patch.object(instagram_public, '_get_bytes', return_value=b'<html>connexion</html>'):
            with self.assertRaisesRegex(RuntimeError, 'non reconnue comme image'):
                instagram_public.collect_public_images(POST, self.folder, browser_html=embed_html())
        self.assertEqual([], list(self.folder.rglob('*.jpg')))

    def test_reel_is_ignored_before_navigation_or_igram(self):
        for path in ('/reel/Abc/', '/reels/Abc/', '/page/reel/Abc/', '/share/reel/Abc/'):
            page = Mock()
            row = {'url': 'https://www.instagram.com' + path}
            with patch.object(curate, 'collect_public_images') as public, patch.object(curate, 'download_from_igram_world') as igram:
                self.assertTrue(curate.handle_instagram(page, row, 'unused', 1, True, False, 'lille'))
            self.assertTrue(row['_skip_instagram'])
            self.assertEqual('Reel ignoré', json.loads(row['inspection_result'])['motif'])
            self.assertEqual([], page.mock_calls)
            public.assert_not_called()
            igram.assert_not_called()

    def test_curate_keeps_the_requested_flyer_if_instagram_playwright_fails(self):
        page = Mock()
        page.goto.side_effect = RuntimeError('timeout')
        row = {'url': POST, 'img_index': '3'}
        chosen = self.folder / 'flyer.jpg'
        with patch.object(curate, 'get_image_dir', return_value=self.folder), \
                patch.object(curate, 'collect_public_images', return_value=([None, None, chosen], '')) as public, \
                patch.object(curate, 'resolve_instagram_location'), \
                patch.object(curate, 'manual_event_payload', return_value={}), \
                patch.object(curate, 'send_event_flyers') as send, \
                patch.object(curate, 'download_from_igram_world') as igram:
            self.assertTrue(curate.handle_instagram(page, row, 'unused', 1, True, False, 'lille', inspect_only=True))
        self.assertEqual({3}, public.call_args.kwargs['positions'])
        self.assertEqual('3', row['_inspection_candidates'][0]['img_index'])
        self.assertEqual('flyer.jpg', row['_inspection_candidates'][0]['image_file'])
        igram.assert_not_called()
        send.assert_not_called()

    def test_post_redirecting_to_reel_is_not_sent_to_any_downloader(self):
        page = Mock()
        page.goto.return_value = Mock(ok=True, url='https://www.instagram.com/reel/Example/')
        row = {'url': POST}
        with patch.object(curate, 'get_image_dir', return_value=self.folder), \
                patch.object(curate, 'collect_public_images') as public, \
                patch.object(curate, 'download_from_igram_world') as igram:
            self.assertTrue(curate.handle_instagram(page, row, 'unused', 1, True, False, 'lille'))
        self.assertTrue(row['_skip_instagram'])
        public.assert_not_called()
        igram.assert_not_called()

    def test_slide_shared_in_url_is_used_unless_excel_selects_a_slide(self):
        page = Mock()
        page.goto.side_effect = RuntimeError('timeout')
        paths = [None, self.folder / 'two.jpg', None, None, None, self.folder / 'six.jpg']
        for query, override, expected in [('2', {}, 2), ('6', {}, 6), ('6', {'img_index': '2'}, 2)]:
            row = {'url': f'{POST}?img_index={query}', **override}
            with patch.object(curate, 'get_image_dir', return_value=self.folder), \
                    patch.object(curate, 'collect_public_images', return_value=(paths, '')) as public, \
                    patch.object(curate, 'resolve_instagram_location'), \
                    patch.object(curate, 'manual_event_payload', return_value={}):
                self.assertTrue(curate.handle_instagram(page, row, 'unused', 1, True, False, 'lille', inspect_only=True))
            self.assertEqual({expected}, public.call_args.kwargs['positions'])
            self.assertEqual(str(expected), row['_inspection_candidates'][0]['img_index'])

    def test_explicit_slides_use_only_their_own_content(self):
        two, six = [self.folder / name for name in ('two.jpg', 'six.jpg')]
        for path in (two, six):
            path.write_bytes(JPEG)
        paths = [None, two, None, None, None, six]
        caption = 'Programmation générale le 22 novembre 2099 à 18 h.'
        with patch.object(curate, 'get_image_dir', return_value=self.folder), \
                patch.object(curate, 'collect_public_images', return_value=(paths, caption)) as public, \
                patch.object(curate, 'resolve_instagram_location'), \
                patch.object(curate, 'complete_missing_fields', side_effect=lambda row, _: row) as ocr, \
                patch.object(curate, 'send_image', return_value=True) as send:
            row = {'url': POST, 'included_img_indexes': '6, 2', 'description': 'Texte commun'}
            self.assertTrue(curate.handle_instagram(None, row, 'unused', 1, True, False, 'lille'))
            self.assertEqual({2, 6}, public.call_args.kwargs['positions'])
            self.assertEqual([two, six], [call.args[0] for call in send.call_args_list])
            self.assertEqual([two, six], [call.args[1] for call in ocr.call_args_list])
            for call in send.call_args_list:
                self.assertNotIn('description', call.args[4])
                self.assertNotIn('start_date', call.args[4])
                self.assertTrue(call.kwargs['allow_image_only_tmp'])
                self.assertTrue(call.kwargs['one_event_per_flyer'])

            send.reset_mock()
            row = {'url': POST + '?img_index=6', 'description': 'Description de la diapo 6'}
            self.assertTrue(curate.handle_instagram(None, row, 'unused', 1, True, False, 'lille'))
        self.assertEqual({6}, public.call_args.kwargs['positions'])
        self.assertEqual(six, send.call_args.args[0])
        self.assertEqual('Description de la diapo 6', send.call_args.args[4]['description'])
        self.assertNotIn('start_date', send.call_args.args[4])

    def test_manual_file_refs_preserve_positions_and_stay_inside_deposit(self):
        folder = self.folder / curate.MANUAL_INSTAGRAM_FOLDER
        folder.mkdir()
        two, six = [folder / name for name in ('deux.jpg', 'six.jpg')]
        for path in (two, six):
            path.write_bytes(JPEG)
        slots, versions = curate.manual_flyer_slots('6=six.jpg;2=deux.jpg', folder, {2, 6})
        self.assertEqual([None, two, None, None, None, six], slots)
        self.assertEqual({two, six}, set(versions))
        for value in ('../deux.jpg', 'https://exemple.fr/deux.jpg', '2=deux.jpg;2=six.jpg'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                curate.manual_flyer_slots(value, folder, None)

    def test_manual_file_main_cleans_up_only_after_committed_confirmation(self):
        folder = self.folder / curate.MANUAL_INSTAGRAM_FOLDER
        folder.mkdir()
        for case in ('committed', 'workbook_changed', 'bo_unconfirmed'):
            with self.subTest(case=case):
                workbook = self.folder / f'{case}.xlsx'
                source = folder / f'{case}.jpg'
                source.write_bytes(JPEG)
                book = openpyxl.Workbook()
                book.active.title = 'Instagram'
                book.active.append(['url', 'status', 'inspection_result', 'image_fichiers'])
                book.active.append([POST + '?img_index=2', 'review', json.dumps({'stage': 'collecte'}), source.name])
                book.save(workbook)
                book.close()

                argv = ['ingest_manual_curate.py', '--zone=lille', '--sheet=Instagram', f'--file={workbook}']
                save = curate.save_curate_workbook

                def commit(wb, path, version):
                    status_col = next(cell.column for cell in wb.active[1] if cell.value == 'status')
                    if case == 'workbook_changed' and wb.active.cell(2, status_col).value == 'done':
                        raise RuntimeError('classeur modifié')
                    self.assertTrue(source.exists())
                    return save(wb, path, version)

                if case == 'bo_unconfirmed':
                    payload = {'success': True, 'inserted': 0, 'skipped': 1}
                else:
                    payload = {'success': True, 'inserted': 1, 'diagnostics': [
                        {'tmp_id': 16, 'reason': 'flyer_a_completer'},
                    ]}
                response = Mock(status_code=200, **{'json.return_value': payload})
                with patch('sys.argv', argv), patch.object(curate, 'AGENT_TOKEN', 'test'), \
                        patch.object(curate, 'resolve_city_id', return_value=1), \
                        patch.object(curate, 'resolve_instagram_location'), \
                        patch.object(curate, 'sync_playwright') as playwright, \
                        patch.object(curate, 'sleep_random'), \
                        patch.object(curate, 'complete_missing_fields', side_effect=lambda row, _: row) as ocr, \
                        patch.object(curate, 'save_curate_workbook', side_effect=commit), \
                        patch.object(curate.requests, 'post', return_value=response) as post, \
                        patch.object(curate, 'collect_public_images') as public, \
                        patch.object(curate, 'download_from_igram_world') as igram:
                    if case == 'workbook_changed':
                        with self.assertRaisesRegex(RuntimeError, 'classeur modifié'):
                            curate.main()
                    else:
                        curate.main()
                playwright.assert_not_called()
                public.assert_not_called()
                igram.assert_not_called()
                ocr.assert_called_once()
                post.assert_called_once()
                self.assertEqual('true', post.call_args.kwargs['data']['allow_image_only_tmp'])
                self.assertEqual('true', post.call_args.kwargs['data']['one_event_per_flyer'])
                book = openpyxl.load_workbook(workbook)
                try:
                    status_col = next(cell.column for cell in book.active[1] if cell.value == 'status')
                    self.assertEqual('done' if case == 'committed' else 'review', book.active.cell(2, status_col).value)
                    self.assertEqual([], curate.read_pending_rows(book.active))
                finally:
                    book.close()
                self.assertEqual(case != 'committed', source.exists())

    def test_cleanup_keeps_referenced_or_replaced_manual_files(self):
        folder = self.folder / curate.MANUAL_INSTAGRAM_FOLDER
        folder.mkdir()
        shared, replaced = [folder / name for name in ('partage.jpg', 'remplace.jpg')]
        for path in (shared, replaced):
            path.write_bytes(JPEG)
        versions = {path: curate.curate_workbook_version(path) for path in (shared, replaced)}
        replaced.write_bytes(JPEG + b'different')
        wb = openpyxl.Workbook()
        sheet = wb.active
        sheet.append(['status', 'image_fichiers'])
        sheet.append(['done', 'partage.jpg;remplace.jpg'])
        sheet.append(['review', 'partage.jpg'])
        self.assertEqual([], curate.cleanup_confirmed_manual_flyers(sheet, versions, folder))
        self.assertTrue(shared.exists())
        self.assertTrue(replaced.exists())
        wb.close()

    def test_curate_falls_back_to_igram_and_keeps_both_errors(self):
        page = Mock()
        page.goto.side_effect = RuntimeError('timeout')
        row = {'url': POST}
        with patch.object(curate, 'get_image_dir', return_value=self.folder), \
                patch.object(curate, 'collect_public_images', side_effect=RuntimeError('Instagram HTTP 403')), \
                patch.object(curate, 'download_from_igram_world', side_effect=RuntimeError('HTTP 422')) as igram, \
                patch.object(curate, 'send_event_flyers') as send:
            self.assertFalse(curate.handle_instagram(page, row, 'unused', 1, True, False, 'lille'))
        igram.assert_called_once()
        self.assertIn('Instagram HTTP 403', row['inspection_result'])
        self.assertIn('HTTP 422', row['inspection_result'])
        self.assertEqual('retry', row['_instagram_status'])
        send.assert_not_called()

    def test_collection_retries_are_bounded_and_legacy_failures_are_not_replayed(self):
        wb = openpyxl.Workbook()
        sheet = wb.active
        sheet.title = 'Instagram'
        sheet.append(['url', 'status', 'inspection_result'])
        sheet.append([POST, 'pending'])
        sheet.append([POST, 'failed'])
        sheet.append([POST, 'review'])
        for attempts, status in [(1, 'retry'), (2, 'retry'), (3, 'review')]:
            rows = curate.read_pending_rows(sheet)
            self.assertEqual([2], [r['row_idx'] for r in rows])
            row = rows[0]
            curate.instagram_collection_failure(row, 'Collecte indisponible.')
            self.assertEqual(status, row['_instagram_status'])
            self.assertEqual(attempts, json.loads(row['inspection_result'])['attempts'])
            sheet.cell(2, 2, status)
            sheet.cell(2, 3, row['inspection_result'])
        self.assertEqual([], curate.read_pending_rows(sheet))
        wb.close()

    def test_http_success_without_confirmed_id_or_with_a_rejection_needs_review(self):
        for payload in [
            {'success': True, 'inserted': 0, 'errors': ['Parsing vide']},
            {'success': True, 'inserted': 0, 'skipped': 1},
            {'success': True, 'inserted': 1, 'diagnostics': []},
            {'success': True, 'inserted': 1, 'diagnostics': [{'tmp_id': 15, 'reason': 'no_date'}]},
        ]:
            response = Mock(status_code=200, **{'json.return_value': payload})
            self.assertFalse(curate.flyer_ingest_result(response)['ok'])
        response = Mock(status_code=200, **{'json.return_value': {
            'success': True, 'inserted': 1, 'diagnostics': [{'tmp_id': 16, 'reason': 'flyer_a_completer'}],
        }})
        self.assertEqual([16], curate.flyer_ingest_result(response)['event_tmp_ids'])
        self.assertTrue(curate.flyer_ingest_result(response)['ok'])

    def test_partial_approval_never_marks_a_planning_row_done(self):
        page = Mock()
        page.goto.side_effect = RuntimeError('timeout')
        row = {'url': POST, 'included_img_indexes': '1,2', 'instagram_content_mode': 'PLANNING_INSTAGRAM'}
        paths = [self.folder / name for name in ['flyer1.jpg', 'flyer2.jpg']]
        for path in paths:
            path.write_bytes(JPEG)
        checkpoints = Mock()
        with patch.object(curate, 'get_image_dir', return_value=self.folder), \
                patch.object(curate, 'collect_public_images', return_value=(paths, '')), \
                patch.object(curate, 'resolve_instagram_location'), \
                patch.object(curate, 'carousel_event_rows', return_value=[(p, dict(row)) for p in paths]), \
                patch.object(curate, 'send_image', side_effect=[True, False]) as send:
            self.assertFalse(curate.handle_instagram(
                page, row, 'unused', 1, True, False, 'lille', before_upload=checkpoints,
            ))
        checkpoints.assert_called_once_with(paths)
        self.assertEqual(2, send.call_count)
        self.assertEqual(1, json.loads(row['inspection_result'])['confirmes'])

    def test_queue_save_preserves_the_previous_file_on_interruption_or_change(self):
        path = self.folder / 'curate_events.xlsm'
        path.write_bytes(b'original')
        version = curate.curate_workbook_version(path)
        workbook = Mock()

        def interrupted(target):
            target.write_bytes(b'incomplete')
            raise OSError('écriture interrompue')

        workbook.save.side_effect = interrupted
        with self.assertRaises(OSError):
            curate.save_curate_workbook(workbook, path, version)
        self.assertEqual(b'original', path.read_bytes())
        self.assertEqual([path], list(self.folder.iterdir()))

        def concurrent_update(target):
            target.write_bytes(b'agent')
            path.write_bytes(b'modification Excel')

        workbook.save.side_effect = concurrent_update
        with self.assertRaisesRegex(RuntimeError, 'modifié pendant'):
            curate.save_curate_workbook(workbook, path, version)
        self.assertEqual(b'modification Excel', path.read_bytes())
        self.assertEqual([path], list(self.folder.iterdir()))

    def test_igram_requires_a_complete_result_and_never_renumbers(self):
        page = Mock(url='https://igram.world/fr1/photo')
        links = Mock()
        links.count.return_value = 3
        links.nth.side_effect = lambda i: Mock(**{'get_attribute.return_value': f'/file/{i}'})
        page.locator.side_effect = lambda selector: links if selector.startswith('.output-list') else Mock()
        photo = Mock(ok=True, headers={'content-type': 'image/jpeg'}, **{'body.return_value': JPEG})
        video = Mock(ok=True, headers={'content-type': 'video/mp4'})
        page.request.get.side_effect = [photo, video, photo]
        with patch.object(curate, 'handle_igram_consent'), patch.object(curate, 'sleep_random'):
            paths = curate.download_from_igram_world(page, POST, self.folder, 'Example')
            self.assertEqual(['ig_Example_1.jpg', None, 'ig_Example_3.jpg'], [p.name if p else None for p in paths])
            video.body.assert_not_called()
            page.request.get.side_effect = [photo, Mock(ok=False, status=422)]
            with self.assertRaisesRegex(RuntimeError, 'diapo 2/3.*HTTP 422'):
                curate.download_from_igram_world(page, POST, self.folder, 'Example')
        self.assertEqual(2, len(list(self.folder.rglob('ig_Example_1.jpg'))))


if __name__ == '__main__':
    unittest.main()
