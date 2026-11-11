import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
from zzupy.app import CASClient

from service import AuthService, LoginError, NetworkError, OperationError, ParsingError


class FakeCAS:
    instances = []

    def __init__(self, account, password):
        self.account = account
        self.password = password
        self.closed = threading.Event()
        self.mfa = self
        self.instances.append(self)

    def is_required(self):
        if self.account == "bad":
            raise LoginError("sensitive upstream message")
        if self.account == "down":
            raise NetworkError("sensitive network details")
        if self.account == "parse":
            raise ParsingError()
        return self.account == "sms"

    def send_sms(self):
        pass

    def verify_sms(self, code):
        if code != "123456":
            raise LoginError("sensitive SMS details")

    def login(self):
        if self.account == "operation":
            raise OperationError()

    def get_identity(self):
        return SimpleNamespace(
            user_uid="20240002" if self.account == "other" else "20240001",
            user_name="测试学生",
            identity_type_name="教师" if self.account == "staff" else "本科生",
        )

    def close(self):
        self.password = None
        self.closed.set()


class AuthServiceTest(unittest.TestCase):
    def setUp(self):
        FakeCAS.instances.clear()
        self.service = AuthService(FakeCAS)
        self.addCleanup(self.service.close)

    def login(self, account="good"):
        return self.service.dispatch("/login", {"account": account, "password": "test-secret"})

    def test_direct_login_returns_only_verified_identity(self):
        status, body = self.login()
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "authenticated", "campus_id": "20240001", "name": "测试学生"})
        self.assertTrue(FakeCAS.instances[-1].closed.is_set())
        self.assertEqual(self.service.pending, {})

    def test_login_does_not_depend_on_campus_dashboard_cards(self):
        def campus_response(request):
            if str(request.url) == CASClient.PERSONAL_INFO_URL:
                self.assertEqual(request.headers["X-Id-Token"], "test-token")
                return httpx2.Response(200, json={
                    "acknowleged": True, "code": 0, "message": None,
                    "data": {"username": "20240001", "roles": [], "attributes": {
                        "organization_id": "1", "identity_type_code": "student",
                        "account_id": "1", "organization_name": "测试学院",
                        "organization_code": "1", "image_url": None,
                        "identity_type_name": "本科生", "identity_type_id": "1",
                        "user_name": "测试学生", "user_id": "1", "user_uid": "20240001",
                    }},
                })
            self.assertEqual(str(request.url), CASClient.PERSONAL_INFO_CARD_URL)
            return httpx2.Response(200, json={"code": 0, "message": None, "data": [
                {"name": name, "icon_url": "", "show_number": True, "amount": amount, "unit": "", "detail_url": "",
                 "is_encryption_show": False, "encryption_show": False}
                for name, amount in [("邮件", "0"), ("一卡通", "--"), ("科研", "0")]
            ]})

        def login(client):
            client.set_token("test-token", "test-refresh-token")
            client._logged_in = True

        with httpx2.Client(transport=httpx2.MockTransport(campus_response)) as client:
            with (
                patch("httpx2.Client", return_value=client),
                patch.object(CASClient, "login", login),
                patch.object(CASClient.MFAClient, "is_required", return_value=False),
            ):
                status, body = AuthService().dispatch(
                    "/login", {"account": "test-account", "password": "test-password"}
                )

        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "authenticated", "campus_id": "20240001", "name": "测试学生"})

    def test_sms_success_consumes_challenge_and_closes_client(self):
        _, pending = self.login("sms")
        self.assertNotIn("campus_id", pending)
        self.assertFalse(FakeCAS.instances[-1].closed.is_set())
        status, body = self.service.dispatch("/verify", {"challenge": pending["challenge"], "code": "123456"})
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "authenticated")
        self.assertTrue(FakeCAS.instances[-1].closed.is_set())
        self.assertEqual(self.service.dispatch("/verify", {"challenge": pending["challenge"], "code": "123456"})[0], 410)

    def test_bad_sms_never_returns_identity_and_requires_restart(self):
        _, pending = self.login("sms")
        status, body = self.service.dispatch("/verify", {"challenge": pending["challenge"], "code": "wrong"})
        self.assertEqual(status, 401)
        self.assertNotIn("campus_id", body)
        self.assertNotIn("sensitive", str(body))
        self.assertTrue(FakeCAS.instances[-1].closed.is_set())
        self.assertEqual(self.service.pending, {})

    def test_expiry_releases_credentials_without_another_request(self):
        service = AuthService(FakeCAS, ttl=0.02)
        self.addCleanup(service.close)
        _, pending = service.dispatch("/login", {"account": "sms", "password": "secret"})
        self.assertTrue(FakeCAS.instances[-1].closed.wait(1))
        self.assertEqual(service.dispatch("/verify", {"challenge": pending["challenge"], "code": "123456"})[0], 410)

    def test_cancel_releases_credentials(self):
        _, pending = self.login("sms")
        self.service.dispatch("/cancel", {"challenge": pending["challenge"]})
        self.assertTrue(FakeCAS.instances[-1].closed.is_set())
        self.assertEqual(self.service.pending, {})

    def test_failures_close_clients_and_hide_upstream_details(self):
        for account, expected in [("bad", 401), ("down", 503), ("parse", 503), ("operation", 503), ("staff", 403)]:
            with self.subTest(account=account):
                status, body = self.login(account)
                self.assertEqual(status, expected)
                self.assertNotIn("sensitive", str(body))
                self.assertNotIn("campus_id", body)
                self.assertTrue(FakeCAS.instances[-1].closed.is_set())

    def test_input_validation(self):
        for data in [None, [], {}, {"account": "x", "password": 5}]:
            self.assertEqual(self.service.dispatch("/login", data)[0], 400)
        self.assertEqual(FakeCAS.instances, [])


if __name__ == "__main__":
    unittest.main()
