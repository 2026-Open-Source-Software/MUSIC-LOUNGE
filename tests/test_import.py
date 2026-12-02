import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import requests

from dotenv import load_dotenv

load_dotenv(override=False)
os.environ['DB_NAME'] = os.environ.get('TEST_DB_NAME', 'music_lounge_test')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as lounge  # noqa: E402
import playlist_service as library  # noqa: E402
import youtube_import as yt  # noqa: E402
from storage import connect_db, init_db  # noqa: E402

A, B, C = 'aaaaaaaaaaa', 'bbbbbbbbbbb', 'ccccccccccc'


def setUpModule():
    os.environ['DB_NAME'] = os.environ.get('TEST_DB_NAME', 'music_lounge_test')
    init_db()


def oembed(status=200, title='IU - Lilac', author='이지금 [IU Official]'):
    response = mock.Mock(status_code=status)
    response.json.return_value = {'title': title, 'author_name': author, 'type': 'video'}
    return response


class NormalizeTests(unittest.TestCase):
    def test_accepts_video_and_playlist_links(self):
        self.assertEqual(yt.normalize_url(f'https://youtu.be/{A}'), f'https://www.youtube.com/watch?v={A}')
        self.assertEqual(yt.normalize_url(f'https://music.youtube.com/watch?v={A}'), f'https://www.youtube.com/watch?v={A}')
        self.assertEqual(
            yt.normalize_url('https://www.youtube.com/playlist?list=PL1234567890'),
            'https://www.youtube.com/playlist?list=PL1234567890',
        )

    def test_rejects_other_hosts_and_schemes(self):
        for url in (
            'http://www.youtube.com/watch?v=' + A,
            'https://evil.com/watch?v=' + A,
            'https://user:pw@youtube.com/watch?v=' + A,
            'https://youtube.com/watch?v=short',
            '',
            None,
            'x' * 3000,
        ):
            with self.assertRaises(library.ValidationError, msg=url):
                yt.normalize_url(url)


class OEmbedTests(unittest.TestCase):
    def setUp(self):
        yt.clear_cache()

    def test_single_video_uses_official_oembed_only(self):
        with mock.patch.object(yt.requests, 'get', return_value=oembed()) as get:
            data = yt.extract(f'https://youtu.be/{A}')
        self.assertEqual(get.call_args.args[0], 'https://www.youtube.com/oembed')
        self.assertEqual(get.call_args.kwargs['params']['url'], f'https://www.youtube.com/watch?v={A}')
        self.assertEqual(
            data['tracks'],
            [{'video_id': A, 'url': f'https://www.youtube.com/watch?v={A}', 'title': 'IU - Lilac', 'artist': '이지금 [IU Official]', 'duration': 0}],
        )

    def test_private_or_embed_disabled_video_is_refused(self):
        for status in (400, 401, 403, 404):
            yt.clear_cache()
            with mock.patch.object(yt.requests, 'get', return_value=oembed(status)):
                with self.assertRaises(yt.MediaError) as caught:
                    yt.extract(f'https://youtu.be/{A}')
            self.assertEqual(caught.exception.status, 422)

    def test_network_errors(self):
        with mock.patch.object(yt.requests, 'get', side_effect=requests.Timeout()):
            with self.assertRaises(yt.MediaError) as caught:
                yt.extract(f'https://youtu.be/{A}')
        self.assertEqual(caught.exception.status, 504)
        with mock.patch.object(yt.requests, 'get', return_value=oembed(500)):
            with self.assertRaises(yt.MediaError):
                yt.extract(f'https://youtu.be/{B}')

    def test_results_are_cached(self):
        with mock.patch.object(yt.requests, 'get', return_value=oembed()) as get:
            yt.video_track(A)
            yt.video_track(A)
        self.assertEqual(get.call_count, 1)

    def test_playlist_link_is_handed_to_the_browser(self):
        with mock.patch.object(yt.requests, 'get', side_effect=AssertionError('no scraping')):
            data = yt.extract('https://www.youtube.com/playlist?list=PL1234567890')
        self.assertEqual(data['playlist_id'], 'PL1234567890')
        self.assertEqual(data['tracks'], [])

    def test_import_videos_skips_invalid_duplicate_and_unavailable(self):
        def fake(url, params, timeout):
            if 'playlist?list=' in params['url']:
                return oembed(title='내 재생목록')
            return oembed(404) if C in params['url'] else oembed(title=params['url'][-11:])

        with mock.patch.object(yt.requests, 'get', side_effect=fake):
            data = yt.import_videos([A, A, 'bad', B, C], 'PL1234567890')
        self.assertEqual([t['video_id'] for t in data['tracks']], [A, B])
        self.assertEqual(data['skipped'], 3)
        self.assertEqual(data['title'], '내 재생목록')
        self.assertFalse(data['limit_reached'])

    def test_one_failing_video_does_not_sink_the_playlist(self):
        def fake(url, params, timeout):
            if B in params['url']:
                raise requests.ConnectionError()
            return oembed()

        with mock.patch.object(yt.requests, 'get', side_effect=fake):
            data = yt.import_videos([A, B])
        self.assertEqual([t['video_id'] for t in data['tracks']], [A])
        self.assertEqual(data['skipped'], 1)
        with mock.patch.object(yt.requests, 'get', side_effect=requests.ConnectionError()):
            with self.assertRaises(yt.MediaError):
                yt.import_videos([C])

    def test_import_videos_limit(self):
        ids = [f'{i:011d}' for i in range(150)]
        with mock.patch.object(yt.requests, 'get', return_value=oembed()) as get:
            data = yt.import_videos(ids)
        self.assertEqual(len(data['tracks']), yt.MAX_TRACKS)
        self.assertTrue(data['limit_reached'])
        self.assertEqual(get.call_count, yt.MAX_TRACKS)

    def test_import_videos_validation(self):
        for ids, playlist in (([], None), ('abc', None), ([A], 'bad id!')):
            with self.assertRaises(library.ValidationError):
                yt.import_videos(ids, playlist)


class ImportRouteTests(unittest.TestCase):
    def setUp(self):
        yt.clear_cache()
        with connect_db() as db:
            row = db.execute("SELECT id FROM users WHERE user_id = 'importer'").fetchone()
            pk = (
                row['id']
                if row
                else db.execute("INSERT INTO users (user_id, password_hash, nickname) VALUES ('importer', 'x', 'importer')").lastrowid
            )
        self.client = lounge.app.test_client()
        with self.client.session_transaction() as s:
            s.update(user_pk=pk, user_id='importer', nickname='importer', session_id='s' * 24)

    def test_login_required(self):
        anonymous = lounge.app.test_client()
        self.assertEqual(anonymous.post('/api/import', json={'url': f'https://youtu.be/{A}'}).status_code, 401)
        self.assertEqual(anonymous.post('/api/import/videos', json={'video_ids': [A]}).status_code, 401)

    def test_import_videos_route(self):
        with mock.patch.object(yt.requests, 'get', return_value=oembed()):
            response = self.client.post('/api/import/videos', json={'video_ids': [A, B]})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(len(response.get_json()['tracks']), 2)

    def test_audio_download_routes_are_gone(self):
        for method in ('get', 'post'):
            response = getattr(self.client, method)(f'/api/playlists/1/audio/{A}')
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(f'/api/playlists/1/audio/{A}/file').status_code, 404)


if __name__ == '__main__':
    unittest.main()