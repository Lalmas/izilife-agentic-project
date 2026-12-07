import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_pages
from instagram import import_posts
from medias import media_curator


class InstagramPostImportTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / 'posts.xlsx'

    def workbook(self, *rows):
        wb = openpyxl.Workbook()
        wb.active.title = 'Instagram'
        wb.active.append(['URL_INSTAGRAM', 'PAGE_ID', 'DESTINATION', 'POSITIONS', 'TAGS_JSON'])
        for row in rows:
            wb.active.append(row)
        wb.save(self.path)
        wb.close()

    def state(self, row=2):
        wb = openpyxl.load_workbook(self.path)
        try:
            return {cell.value: wb.active.cell(row, cell.column).value for cell in wb.active[1]}
        finally:
            wb.close()

    @staticmethod
    def collect(url, folder):
        files = [folder / name for name in ('z.jpg', 'b.mp4', 'a.png')]
        for file in files:
            file.write_bytes(file.name.encode())
        return files, 'Légende officielle simulée'

    def test_selects_in_source_order_and_keeps_files_when_upload_fails(self):
        self.workbook(['https://instagram.com/p/Post1/?img_index=2', 17, 'PLACE-12', '3;2', '{"2":["SHOP-3"],"3":["EVENT:agenda"]}'])
        submit = Mock(side_effect=RuntimeError('BO indisponible'))
        stats = import_posts.run(self.path, 'local', collect=self.collect, submit=submit)
        self.assertEqual(1, stats['retry'])
        failed = self.state()
        self.assertEqual('retry', failed['STATUS'])
        self.assertEqual('BO indisponible', failed['ERREUR'])
        _, files, _ = submit.call_args.args
        self.assertTrue(all(path.is_file() for path in files))

        submit.reset_mock(side_effect=True)
        submit.return_value = {'created': True, 'post_id': 74}
        collect_again = Mock(side_effect=AssertionError('le cache doit être réutilisé'))
        stats = import_posts.run(self.path, 'local', collect=collect_again, submit=submit)
        self.assertEqual(1, stats['done'])
        payload, files, env = submit.call_args.args
        self.assertEqual(['a.png'], [file.name for file in files])
        self.assertEqual('local', env)
        self.assertEqual({
            'page_id': 17, 'target_type': 'PLACE', 'target_ref': '12',
            'source_url': 'https://www.instagram.com/p/Post1/', 'caption': 'Légende officielle simulée',
            'items': [{'file_index': 0, 'tag_refs': ['EVENT:agenda']}],
        }, payload)
        self.assertEqual(74, self.state()['POST_ID'])
        self.assertIn('1 vidéo(s) ignorée(s)', self.state()['RESULTAT'])
        submit.assert_called_once()
        import_posts.run(self.path, 'local', collect=collect_again, submit=submit)
        submit.assert_called_once()

    def test_unavailable_collection_keeps_row_and_partial_files(self):
        self.workbook(['https://instagram.com/p/a/', 17], ['https://instagram.com/reel/b/', None, 'SHOP:test'])

        def partial(url, directory):
            if '/a/' in url:
                (directory / 'partial.jpg').touch()
                raise RuntimeError('Collecteur indisponible')
            return self.collect(url, directory)

        submit = Mock(return_value={'created': False, 'post_id': 75})
        stats = import_posts.run(self.path, 'local', collect=partial, submit=submit)
        self.assertEqual(1, stats['retry'])
        self.assertEqual(1, stats['duplicate'])
        self.assertEqual('https://instagram.com/p/a/', self.state()['URL_INSTAGRAM'])
        self.assertIn('Collecteur indisponible', self.state()['ERREUR'])
        self.assertIn('fichiers partiels conservés', self.state()['ERREUR'])
        self.assertEqual(1, len(list(self.path.with_suffix('.medias').rglob('partial.jpg'))))
        self.assertEqual('duplicate', self.state(3)['STATUS'])
        self.assertNotIn('page_id', submit.call_args.args[0])
        self.assertEqual('test', submit.call_args.args[0]['target_ref'])

    def test_default_queue_imports_one_image_using_page_username_in_one_run(self):
        with patch.object(import_posts, 'drive_workspace_root', return_value=self.path.parent):
            queue = import_posts.default_workbook('staging')
            self.assertEqual(self.path.parent / 'izilife' / 'instagram' / 'publications.xlsx', queue)
            wb = openpyxl.load_workbook(queue)
            try:
                self.assertEqual(['URL_INSTAGRAM', 'PAGE', 'POSITIONS'], [cell.value for cell in wb.active[1][:3]])
                wb.active.append(['https://instagram.com/p/simple/', '@lille-addict'])
                wb.save(queue)
            finally:
                wb.close()
            self.assertEqual(queue, import_posts.default_workbook('staging'))

        def one_image(url, folder):
            file = folder / 'image.jpg'
            file.write_bytes(b'fake jpg')
            return [file], 'Photo'

        submit = Mock(return_value={'created': True, 'post_id': 18})
        stats = import_posts.run(queue, 'staging', collect=one_image, submit=submit, headless=True)
        self.assertEqual(1, stats['done'])
        submit.assert_called_once()
        payload, files, env = submit.call_args.args
        self.assertEqual('lille-addict', payload['page_ref'])
        self.assertNotIn('page_id', payload)
        self.assertEqual([{'file_index': 0, 'tag_refs': []}], payload['items'])
        self.assertEqual(['image.jpg'], [path.name for path in files])
        self.assertEqual('staging', env)

    def test_comma_separated_selection_keeps_only_the_requested_files(self):
        self.workbook(['https://instagram.com/p/select/', None, 'PAGE:lille-addict', '1, 2, 3, 4'])

        def five_images(url, folder):
            files = [folder / f'{position}.jpg' for position in range(1, 6)]
            for file in files:
                file.touch()
            return files, ''

        submit = Mock(return_value={'created': True, 'post_id': 19})
        stats = import_posts.run(self.path, 'local', collect=five_images, submit=submit)
        self.assertEqual(1, stats['done'])
        self.assertEqual(['1.jpg', '2.jpg', '3.jpg', '4.jpg'], [file.name for file in submit.call_args.args[1]])

    def test_video_only_is_skipped_without_sending_a_post(self):
        self.workbook(['https://instagram.com/reel/video/', 2])
        submit = Mock()
        stats = import_posts.run(self.path, 'local', collect=lambda *_: ([None], ''), submit=submit)
        self.assertEqual(1, stats['skipped'])
        self.assertEqual('skipped', self.state()['STATUS'])
        submit.assert_not_called()

    def test_collect_only_and_confirmation_of_scope_on_transport(self):
        self.workbook(['https://instagram.com/p/a/', 2])
        submit = Mock()
        original = self.path.read_bytes()
        import_posts.run(self.path, 'local', dry_run=True, collect=self.collect, submit=submit)
        self.assertEqual(original, self.path.read_bytes())
        import_posts.run(self.path, 'local', collect_only=True, collect=self.collect, submit=submit)
        self.assertEqual('collected', self.state()['STATUS'])
        submit.assert_not_called()

        payload = {'target_type': 'PLACE', 'target_ref': '12', 'page_id': 2, 'items': []}
        failed_probe = Mock(ok=False)
        upload = Mock(ok=True)
        upload.json.return_value = {'success': True, 'created': True, 'post_id': 99}
        supported_probe = Mock(ok=True)
        supported_probe.json.return_value = {'contract': 'instagram-scope-v1', 'scopes': ['PAGE', 'PLACE', 'SHOP']}
        with patch.object(agent_pages, 'load_env'), patch.dict(agent_pages.os.environ, {'IZILIFE_AGENT_TOKEN': 'fake'}):
            with patch.object(agent_pages.requests, 'post', return_value=failed_probe) as post:
                with self.assertRaisesRegex(ValueError, 'ne confirme pas'):
                    agent_pages.submit_instagram_post(payload, [], 'local')
                post.assert_called_once()
                self.assertNotIn('page_id', post.call_args.kwargs['json'])
            with patch.object(agent_pages.requests, 'post', side_effect=[supported_probe, upload]) as post:
                file = self.path.parent / 'image.jpg'
                file.write_bytes(b'fake jpg')
                agent_pages.submit_instagram_post(payload, [file], 'local')
                sent = post.call_args.kwargs
                self.assertEqual('instagram-scope-v1', json.loads(sent['data']['payload'])['contract'])
                self.assertEqual('media[]', sent['files'][0][0])

    def test_place_shop_image_ownership_uses_existing_media_context_contract(self):
        file = self.path.parent / 'image.jpg'
        file.write_bytes(b'fake jpg')
        response = Mock()
        response.json.return_value = {'success': True}
        with patch.object(media_curator.requests, 'post', return_value=response) as post, patch.dict(media_curator.os.environ, {'IZILIFE_AGENT_TOKEN': 'fake'}):
            for scope in ('PLACE', 'SHOP'):
                media_curator.upload(file, {'SCOPE_TYPE': scope, 'SCOPE_REF': '12', 'BELONGS_TO_SCOPE': 'OUI'}, False, 'local')
                data = post.call_args.kwargs['data']
                self.assertEqual((scope, '12', 'oui'), (data['scope_type'], data['scope_ref'], data['belongs_to_scope']))
                self.assertTrue(post.call_args.args[0].endswith('/scraper/agentAddScopedMedia'))
            media_curator.upload(file, {'SCOPE_TYPE': 'PLACE', 'SCOPE_REF': '12', 'BELONGS_TO_SCOPE': 'NON',
                                      'OWNER_PAGE_STRING_ID': 'izilife', 'TAG_REFS': 'SHOP-72'}, False, 'local')
            data = post.call_args.kwargs['data']
            self.assertEqual(('non', 'izilife', ['SHOP-72']), (data['belongs_to_scope'], data['owner_page_string_id'], json.loads(data['tag_refs'])))

    def test_collector_records_video_positions_and_saves_only_images(self):
        import media_downloader

        page = Mock(url='https://igram.world/fr/photo')
        controls, links, captions = Mock(), Mock(), Mock()
        page.locator.side_effect = [controls, controls, links, captions]
        links.count.return_value = 2
        links.nth.side_effect = [Mock(**{'get_attribute.return_value': '/second'}), Mock(**{'get_attribute.return_value': '/first'})]
        captions.evaluate_all.return_value = ['La vraie légende']
        video = Mock(ok=True, headers={'content-type': 'video/webm'}, **{'body.return_value': b'v' * 6000})
        photo = Mock(ok=True, headers={'content-type': 'image/png'}, **{'body.return_value': b'i' * 6000})
        page.request.get.side_effect = [video, photo]
        metadata = {}
        with patch.object(media_downloader, 'open_type_tool'), patch.object(media_downloader, 'sleep_random'), patch.object(media_downloader, 'close_igram_ad_popup'):
            paths = media_downloader.download_one_url(page, 'https://www.instagram.com/p/demo/', 'carousel',
                                                       self.path.parent, self.path.parent, post_metadata=metadata, images_only=True)
        self.assertEqual(['ig_demo_2.png'], [file.name for file in paths])
        self.assertEqual([1], metadata['video_positions'])
        video.body.assert_not_called()
        self.assertEqual('La vraie légende', metadata['caption'])
        page.locator.side_effect = [controls, controls, links, captions]
        links.count.return_value = 1
        links.nth.side_effect = [Mock(**{'get_attribute.return_value': '/first'})]
        page.request.get.side_effect = [photo]
        with patch.object(media_downloader, 'open_type_tool'), patch.object(media_downloader, 'sleep_random'), patch.object(media_downloader, 'close_igram_ad_popup'):
            paths = media_downloader.download_one_url(page, 'https://www.instagram.com/p/single/', 'carousel',
                                                       self.path.parent, self.path.parent, post_metadata={}, images_only=True)
        self.assertEqual(['ig_single_1.png'], [file.name for file in paths])


if __name__ == '__main__':
    unittest.main()
