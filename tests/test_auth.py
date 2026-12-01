"""로그인과 회원가입 분리, 로그인 후 돌아갈 주소(next) 검사."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ['MUSIC_LOUNGE_DB'] = str(Path(_tmp) / 'test.sqlite3')
os.environ.pop('DB_PATH', None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as lounge  # noqa: E402
from storage import connect_db, init_db  # noqa: E402

JSON = {'Accept': 'application/json'}


def setUpModule():
    os.environ['MUSIC_LOUNGE_DB'] = str(Path(_tmp) / 'test.sqlite3')
    init_db()


def tearDownModule():
    shutil.rmtree(_tmp, ignore_errors=True)


class AuthTest(unittest.TestCase):
    def setUp(self):
        with connect_db() as db:
            db.execute('DELETE FROM users')
        self.client = lounge.app.test_client()

    def signup(self, user_id='new_user', password='pw-1234', nickname='새사용자', **extra):
        return self.client.post('/signup', data={'user_id': user_id, 'password': password, 'nickname': nickname, **extra}, headers=JSON)

    def login(self, user_id='new_user', password='pw-1234', **extra):
        return self.client.post('/login', data={'user_id': user_id, 'password': password, **extra}, headers=JSON)

    def test_pages(self):
        login_page = self.client.get('/login').get_data(as_text=True)
        signup_page = self.client.get('/signup').get_data(as_text=True)
        self.assertNotIn('name="nickname"', login_page)
        self.assertIn('name="nickname"', signup_page)
        self.assertIn('action="/signup"', signup_page)

    def test_signup_creates_account_and_logs_in(self):
        response = self.signup()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['redirect_url'], '/mypage')
        self.assertEqual(self.client.get('/api/me').status_code, 200)

    def test_signup_needs_nickname(self):
        self.assertEqual(self.signup(nickname='').status_code, 400)

    def test_signup_rejects_taken_id(self):
        self.signup()
        self.assertEqual(self.signup(nickname='다른사람').status_code, 409)

    def test_login_does_not_create_accounts(self):
        response = self.login(user_id='nobody_here')
        self.assertEqual(response.status_code, 401)
        with connect_db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM users').fetchone()[0], 0)

    def test_login_with_id_and_password_only(self):
        self.signup()
        self.client.post('/logout')
        self.assertEqual(self.login(password='wrong').status_code, 401)
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/me').get_json()['nickname'], '새사용자')

    def test_next_goes_back_to_lounge(self):
        response = self.signup(next='/?room=ballad')
        self.assertEqual(response.get_json()['redirect_url'], '/?room=ballad')

    def test_next_rejects_other_sites(self):
        self.signup()
        for unsafe in ('//evil.com', 'https://evil.com', '/\\evil.com', 'javascript:alert(1)'):
            self.client.post('/logout')
            self.assertEqual(self.login(next=unsafe).get_json()['redirect_url'], '/mypage', unsafe)


if __name__ == '__main__':
    unittest.main()
