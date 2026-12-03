import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(override=False)
os.environ['DB_NAME'] = os.environ.get('TEST_DB_NAME', 'music_lounge_test')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as lounge  # noqa: E402
import playlist_service as library  # noqa: E402
from storage import connect_db, init_db  # noqa: E402


def setUpModule():
    os.environ['DB_NAME'] = os.environ.get('TEST_DB_NAME', 'music_lounge_test')
    init_db()
    # 테스트에서는 나간 뒤 기다리지 않고 바로 방장 넘기기·빈 방 닫기를 확인해요
    lounge.ROOM_DEPARTURE_GRACE_SECONDS = 0


def vid(n):
    return f'video{n:06d}'


def song(n):
    return {'title': f'곡{n}', 'url': f'https://www.youtube.com/watch?v={vid(n)}'}


def make_user(user_id):
    with connect_db() as db:
        row = db.execute('SELECT id FROM users WHERE user_id = %s', (user_id,)).fetchone()
        if row:
            return row['id']
        return db.execute(
            "INSERT INTO users (user_id, password_hash, nickname) VALUES (%s, 'x', %s)",
            (user_id, user_id),
        ).lastrowid


def client_for(pk, user_id):
    client = lounge.app.test_client()
    with client.session_transaction() as s:
        s.update(user_pk=pk, user_id=user_id, nickname=user_id, session_id=(user_id * 24)[:24])
    return client


class RoomTests(unittest.TestCase):
    def setUp(self):
        with connect_db() as db:
            db.execute('DELETE FROM room_messages')
            db.execute('DELETE FROM playlist_rooms')
            db.execute('DELETE FROM playlists')
        self.host_pk = make_user('host_user')
        self.guest_pk = make_user('guest_user')
        self.host = client_for(self.host_pk, 'host_user')
        self.guest = client_for(self.guest_pk, 'guest_user')
        self.playlist = library.create_playlist(
            self.host_pk, 'host_user', {'title': '방 목록', 'songs': [song(1), song(2), song(3)], 'room': 'ballad'}
        )

    def create(self, client=None, playlist_id=None, lounge_room='ballad'):
        return (client or self.host).post(
            f'/api/rooms/{lounge_room}/playlist-rooms',
            json={'playlist_id': playlist_id or self.playlist['id']},
        )

    def control(self, room_id, client=None, **data):
        return (client or self.host).post(f'/api/playlist-rooms/{room_id}/control', json=data)

    def room_id(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()['data']['room_id']

    # ---- 방 만들기 권한 --------------------------------------------------------------------------

    def test_login_required(self):
        anonymous = lounge.app.test_client()
        self.assertEqual(anonymous.post('/api/rooms/ballad/playlist-rooms', json={'playlist_id': 1}).status_code, 401)
        self.assertEqual(anonymous.post('/api/playlist-rooms/1/control', json={'action': 'play'}).status_code, 401)

    def test_cannot_open_room_with_someone_elses_private_playlist(self):
        response = self.create(client=self.guest)
        self.assertEqual(response.status_code, 403)

    def test_can_open_room_with_playlist_shared_in_this_lounge_only(self):
        library.change_playlist(self.host_pk, self.playlist['id'], share=('ballad', True))
        self.assertEqual(self.create(client=self.guest).status_code, 201)
        self.assertEqual(self.create(client=self.guest, lounge_room='rnb').status_code, 403)

    def test_playlist_without_playable_songs_is_rejected(self):
        with connect_db() as db:
            db.execute(
                'UPDATE playlists SET songs = %s WHERE id = %s',
                (json.dumps({'room': 'ballad', 'shared_rooms': ['ballad'], 'songs': ['예전 곡 제목']}), self.playlist['id']),
            )
        self.assertEqual(self.create().status_code, 400)

    def test_room_starts_paused_on_first_playable_song(self):
        with connect_db() as db:
            db.execute(
                'UPDATE playlists SET songs = %s WHERE id = %s',
                (
                    json.dumps({'room': 'ballad', 'shared_rooms': ['ballad'], 'songs': ['예전 곡 제목', library.youtube_track(song(2))]}),
                    self.playlist['id'],
                ),
            )
        room_id = self.room_id()
        playback = self.guest.get(f'/api/playlist-rooms/{room_id}').get_json()['data']['playback']
        self.assertEqual(playback['current_track_index'], 1)
        self.assertFalse(playback['is_playing'])

    def test_room_tracks_keep_playlist_index_and_skip_unplayable(self):
        songs = ['예전 곡 제목', library.youtube_track(song(2)), library.youtube_track(song(3))]
        tracks = lounge.room_tracks(songs)
        self.assertEqual([t['index'] for t in tracks], [1, 2])
        self.assertEqual(tracks[0]['title'], '곡2')

    # ---- 재생 제어 -----------------------------------------------------------------------------

    def test_only_host_controls_playback(self):
        room_id = self.room_id()
        self.assertEqual(self.control(room_id, client=self.guest, action='play').status_code, 403)
        self.assertEqual(self.control(room_id, action='dance').status_code, 400)
        self.assertEqual(self.control(room_id, action='seek', position_sec='abc').status_code, 400)

    def test_control_transitions_and_server_time(self):
        room_id = self.room_id()
        data = self.control(room_id, action='play', position_sec=12.5).get_json()['data']
        self.assertTrue(data['is_playing'])
        self.assertEqual(data['current_position_sec'], 12.5)
        self.assertIn('server_time', data)
        data = self.control(room_id, action='pause', position_sec=20).get_json()['data']
        self.assertFalse(data['is_playing'])
        data = self.control(room_id, action='next_track').get_json()['data']
        self.assertEqual((data['current_track_index'], data['current_position_sec'], data['is_playing']), (1, 0.0, True))
        self.assertEqual([t['video_id'] for t in data['upcoming_tracks']], [vid(3)])
        data = self.control(room_id, action='prev_track').get_json()['data']
        self.assertEqual(data['current_track_index'], 0)
        data = self.control(room_id, action='change_track', track_index=2).get_json()['data']
        self.assertEqual(data['current_track']['video_id'], vid(3))
        data = self.control(room_id, action='next_track').get_json()['data']
        self.assertEqual(data['current_track_index'], 2)  # 마지막 곡에서 다음 곡: 멈춤
        self.assertFalse(data['is_playing'])

    def test_synchronized_position(self):
        past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        self.assertAlmostEqual(lounge.compute_synchronized_position(5, True, past), 15, delta=0.5)
        self.assertEqual(lounge.compute_synchronized_position(5, False, past), 5)
        self.assertEqual(lounge.compute_synchronized_position(5, True, past, duration=12), 12)
        self.assertEqual(lounge.compute_synchronized_position(5, True, 'not a time'), 5)

    # ---- 종료·목록·채팅 ------------------------------------------------------------------------

    def test_only_host_closes_and_closed_room_is_gone(self):
        room_id = self.room_id()
        self.assertEqual(self.guest.delete(f'/api/playlist-rooms/{room_id}').status_code, 403)
        self.assertEqual(self.host.delete(f'/api/playlist-rooms/{room_id}').status_code, 200)
        self.assertEqual(self.guest.get(f'/api/playlist-rooms/{room_id}').status_code, 404)
        self.assertEqual(self.control(room_id, action='play').status_code, 404)
        self.assertEqual(self.guest.post(f'/api/playlist-rooms/{room_id}/messages', json={'text': '안녕'}).status_code, 404)

    def test_list_hides_idle_empty_rooms(self):
        fresh, idle = self.room_id(), self.room_id()
        old = (datetime.now(timezone.utc) - timedelta(seconds=lounge.ROOM_IDLE_SECONDS + 60)).isoformat()
        with connect_db() as db:
            db.execute('UPDATE playlist_rooms SET synced_at = %s WHERE id = %s', (old, idle))
        rooms = self.guest.get('/api/rooms/ballad/playlist-rooms').get_json()['data']
        self.assertEqual([r['room_id'] for r in rooms], [fresh])
        with connect_db() as db:
            self.assertEqual(db.execute('SELECT status FROM playlist_rooms WHERE id = %s', (idle,)).fetchone()['status'], 'CLOSED')

    def test_room_chat(self):
        room_id = self.room_id()
        self.assertEqual(self.guest.post(f'/api/playlist-rooms/{room_id}/messages', json={'text': ''}).status_code, 400)
        self.assertEqual(self.guest.post(f'/api/playlist-rooms/{room_id}/messages', json={'text': 'x' * 301}).status_code, 400)
        response = self.guest.post(f'/api/playlist-rooms/{room_id}/messages', json={'text': '같이 들어요'})
        self.assertEqual(response.status_code, 201)
        history = self.host.get(f'/api/playlist-rooms/{room_id}/messages').get_json()
        self.assertEqual([m['text'] for m in history], ['같이 들어요'])

    def test_sync_is_broadcast_to_room_connections(self):
        room_id = self.room_id()
        conn = lounge.hub.playlist_room_join(room_id, 't' * 32, 'guest_user', 'guest_user', 's' * 24)
        try:
            while not conn['queue'].empty():
                conn['queue'].get_nowait()  # 입장 알림(room_presence) 비우기
            self.control(room_id, action='play', position_sec=3)
            kind, data = conn['queue'].get_nowait()
            self.assertEqual(kind, 'room_sync')
            self.assertTrue(data['is_playing'])
        finally:
            lounge.hub.playlist_room_leave(room_id, 't' * 32)

    # ---- 방장이 나갔을 때 --------------------------------------------------------------------------

    def join(self, room_id, user_id, token_char):
        token = token_char * 32
        lounge.hub.playlist_room_join(room_id, token, user_id, user_id, (user_id * 24)[:24])
        return token

    def leave(self, room_id, client, token, exit=False):
        response = client.post(f'/api/playlist-rooms/{room_id}/leave', json={'connection': token, 'exit': exit})
        self.assertEqual(response.status_code, 200)

    def status(self, room_id):
        with connect_db() as db:
            return db.execute('SELECT status, host_id FROM playlist_rooms WHERE id = %s', (room_id,)).fetchone()

    def test_host_is_handed_to_oldest_member_when_host_leaves(self):
        make_user('third_user')
        room_id = self.room_id()
        host_token = self.join(room_id, 'host_user', 'h')
        guest_token = self.join(room_id, 'guest_user', 'g')
        third_token = self.join(room_id, 'third_user', 'k')
        try:
            self.leave(room_id, self.host, host_token)
            row = self.status(room_id)
            self.assertEqual(row['status'], 'ACTIVE')
            self.assertEqual(row['host_id'], self.guest_pk)  # 가장 먼저 들어온 남은 사람
            # 새 방장은 재생을 조작할 수 있고, 예전 방장은 못 해요
            self.assertEqual(self.control(room_id, client=self.guest, action='play', position_sec=0).status_code, 200)
            self.assertEqual(self.control(room_id, client=self.host, action='pause', position_sec=1).status_code, 403)
            self.assertTrue(self.guest.get(f'/api/playlist-rooms/{room_id}').get_json()['data']['is_host'])
        finally:
            for token in (guest_token, third_token):
                lounge.hub.playlist_room_leave(room_id, token)

    def test_host_change_is_announced(self):
        room_id = self.room_id()
        host_token = self.join(room_id, 'host_user', 'h')
        guest_token = self.join(room_id, 'guest_user', 'g')
        conn = lounge.hub.playlist_room_conns[room_id][guest_token]
        try:
            while not conn['queue'].empty():
                conn['queue'].get_nowait()
            self.leave(room_id, self.host, host_token)
            events = []
            while not conn['queue'].empty():
                events.append(conn['queue'].get_nowait())
            changed = [data for kind, data in events if kind == 'room_host_changed']
            self.assertEqual(len(changed), 1)
            self.assertEqual(changed[0]['host']['nickname'], 'guest_user')
            self.assertNotIn('user_id', changed[0]['host'])
        finally:
            lounge.hub.playlist_room_leave(room_id, guest_token)

    def test_room_closes_when_last_person_leaves(self):
        room_id = self.room_id()
        host_token = self.join(room_id, 'host_user', 'h')
        guest_token = self.join(room_id, 'guest_user', 'g')
        self.leave(room_id, self.guest, guest_token)
        self.assertEqual(self.status(room_id)['status'], 'ACTIVE')  # 방장이 남아 있어요
        self.leave(room_id, self.host, host_token)
        self.assertEqual(self.status(room_id)['status'], 'CLOSED')
        self.assertEqual(self.guest.get(f'/api/playlist-rooms/{room_id}').status_code, 404)

    def test_host_keeps_room_when_reconnecting(self):
        # 방장이 다른 탭(연결)으로 아직 남아 있으면 방장도 방도 그대로예요
        room_id = self.room_id()
        old_token = self.join(room_id, 'host_user', 'h')
        new_token = self.join(room_id, 'host_user', 'n')
        guest_token = self.join(room_id, 'guest_user', 'g')
        try:
            self.leave(room_id, self.host, old_token)
            row = self.status(room_id)
            self.assertEqual((row['status'], row['host_id']), ('ACTIVE', self.host_pk))
        finally:
            for token in (new_token, guest_token):
                lounge.hub.playlist_room_leave(room_id, token)

    def test_exit_button_hands_over_without_waiting(self):
        # 나가기 버튼(exit=true)은 기다리는 시간과 상관없이 바로 방장을 넘겨요
        room_id = self.room_id()
        host_token = self.join(room_id, 'host_user', 'h')
        guest_token = self.join(room_id, 'guest_user', 'g')
        lounge.ROOM_DEPARTURE_GRACE_SECONDS = 60
        try:
            self.leave(room_id, self.host, host_token, exit=True)
            self.assertEqual(self.status(room_id)['host_id'], self.guest_pk)
        finally:
            lounge.ROOM_DEPARTURE_GRACE_SECONDS = 0
            lounge.hub.playlist_room_leave(room_id, guest_token)


if __name__ == '__main__':
    unittest.main()