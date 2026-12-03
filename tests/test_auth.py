"""로그인과 회원가입 분리, 로그인 후 돌아갈 주소(next) 검사."""
import os
import sys
import unittest
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(override=False)
os.environ['DB_NAME'] = os.environ.get('TEST_DB_NAME', 'music_lounge_test')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as lounge  # noqa: E402
from storage import connect_db, init_db  # noqa: E402

JSON = {'Accept': 'application/json'}


# 다른 테스트가 만든 사용자는 건드리지 않도록, 이 파일에서 쓰는 아이디는 모두 auth_로 시작합니다
PREFIX = 'auth_'


def setUpModule():
    os.environ['DB_NAME'] = os.environ.get('TEST_DB_NAME', 'music_lounge_test')
    init_db()


def clear_auth_users():
    with connect_db() as db:
        db.execute('DELETE FROM users WHERE user_id LIKE %s', (PREFIX + '%',))


def tearDownModule():
    clear_auth_users()


def count_auth_users():
    with connect_db() as db:
        return db.execute('SELECT COUNT(*) AS n FROM users WHERE user_id LIKE %s', (PREFIX + '%',)).fetchone()['n']


class AuthTest(unittest.TestCase):
    def setUp(self):
        clear_auth_users()
        self.client = lounge.app.test_client()

    def signup(self, user_id='auth_new_user', password='pw-1234', nickname='새사용자', **extra):
        data = {'user_id': user_id, 'password': password, 'password_confirm': password, 'nickname': nickname, **extra}
        return self.client.post('/signup', data=data, headers=JSON)

    def login(self, user_id='auth_new_user', password='pw-1234', **extra):
        return self.client.post('/login', data={'user_id': user_id, 'password': password, **extra}, headers=JSON)

    def test_pages(self):
        login_page = self.client.get('/login').get_data(as_text=True)
        signup_page = self.client.get('/signup').get_data(as_text=True)
        self.assertNotIn('name="nickname"', login_page)
        self.assertIn('name="nickname"', signup_page)
        self.assertIn('action="/signup"', signup_page)
        self.assertNotIn('name="password_confirm"', login_page)
        self.assertIn('name="password_confirm"', signup_page)

    def test_signup_creates_account_and_logs_in(self):
        response = self.signup()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['redirect_url'], '/mypage')
        self.assertEqual(self.client.get('/api/me').status_code, 200)

    def test_signup_needs_nickname(self):
        self.assertEqual(self.signup(nickname='').status_code, 400)

    def test_signup_needs_matching_password_confirm(self):
        self.assertEqual(self.signup(password_confirm='different').status_code, 400)
        self.assertEqual(self.signup(password_confirm='').status_code, 400)
        self.assertEqual(count_auth_users(), 0)

    def test_check_id(self):
        self.assertEqual(self.client.get('/api/users/check-id?user_id=auth_new_user').get_json()['available'], True)
        self.signup()
        self.assertEqual(self.client.get('/api/users/check-id?user_id=auth_new_user').get_json()['available'], False)
        self.assertEqual(self.client.get('/api/users/check-id?user_id=a!').status_code, 400)

    def test_logged_in_user_skips_login_pages(self):
        self.signup()
        for page in ('/login', '/signup'):
            response = self.client.get(page)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.headers['Location'].endswith('/mypage'))
        response = self.client.get('/login?next=/%3Froom%3Dballad')
        self.assertTrue(response.headers['Location'].endswith('/?room=ballad'))
        self.assertTrue(self.client.get('/login?next=//evil.com').headers['Location'].endswith('/mypage'))

    def test_signup_rejects_taken_id(self):
        self.signup()
        self.assertEqual(self.signup(nickname='다른사람').status_code, 409)

    def test_login_does_not_create_accounts(self):
        response = self.login(user_id='auth_nobody')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(count_auth_users(), 0)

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
