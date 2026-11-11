"""Local CAS bridge. Pending credentials live only until verification or expiry."""

import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from httpx2 import HTTPError
from loguru import logger
from zzupy.app import CASClient
from zzupy.exception import LoginError, NetworkError, OperationError, ParsingError
from zzupy.model.auth import PersonalInfoModel

logger.disable("zzupy")


class AuthError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


class CampusCASClient(CASClient):
    def get_identity(self):
        response = self._client.get(
            self.PERSONAL_INFO_URL, headers={"X-Id-Token": self._require_user_token()}
        )
        response.raise_for_status()
        profile = PersonalInfoModel.model_validate(response.json())
        if profile.code != 0:
            raise OperationError()
        return profile.data.attributes


class AuthService:
    def __init__(self, factory=CampusCASClient, ttl=300):
        self.factory = factory
        self.ttl = ttl
        self.pending = {}
        self.lock = threading.Lock()

    def discard(self, challenge):
        with self.lock:
            entry = self.pending.pop(challenge, None)
        if entry:
            client, timer = entry
            timer.cancel()
            client.close()

    def close(self):
        with self.lock:
            challenges = list(self.pending)
        for challenge in challenges:
            self.discard(challenge)

    @staticmethod
    def identity(client):
        client.login()
        info = client.get_identity()
        if not info.user_uid or not info.user_name:
            raise AuthError(502, "校园认证未返回完整身份信息。")
        if not any(word in info.identity_type_name for word in ("学生", "本科", "研究生", "硕士", "博士")):
            raise AuthError(403, "此入口仅供学生使用。")
        return {"status": "authenticated", "campus_id": info.user_uid, "name": info.user_name}

    def login(self, account, password):
        client = self.factory(account, password)
        retained = False
        try:
            if client.mfa.is_required():
                client.mfa.send_sms()
                challenge = secrets.token_urlsafe(32)
                timer = threading.Timer(self.ttl, self.discard, args=(challenge,))
                timer.daemon = True
                with self.lock:
                    self.pending[challenge] = (client, timer)
                timer.start()
                retained = True
                return {"status": "mfa_required", "challenge": challenge, "expires_in": self.ttl}
            return self.identity(client)
        finally:
            if not retained:
                client.close()

    def verify(self, challenge, code):
        with self.lock:
            entry = self.pending.pop(challenge, None)
        if entry is None:
            raise AuthError(410, "验证已过期，请重新登录。")
        client, timer = entry
        timer.cancel()
        try:
            client.mfa.verify_sms(code)
            return self.identity(client)
        finally:
            client.close()

    def dispatch(self, path, data):
        try:
            fields = {"/login": ("account", "password"), "/verify": ("challenge", "code"),
                      "/cancel": ("challenge",)}
            if path not in fields:
                raise AuthError(404, "接口不存在。")
            if not isinstance(data, dict) or any(
                not isinstance(data.get(key), str) or not data[key] for key in fields[path]
            ):
                raise AuthError(400, "请填写完整的登录信息。")
            if path == "/login":
                return 200, self.login(data["account"], data["password"])
            if path == "/verify":
                return 200, self.verify(data["challenge"], data["code"])
            self.discard(data["challenge"])
            return 200, {"status": "cancelled"}
        except AuthError as exc:
            return exc.status, {"message": exc.message}
        except LoginError:
            return 401, {"message": "账号、密码或验证码验证失败，请重新登录。"}
        except (NetworkError, OperationError, ParsingError, HTTPError, ValueError):
            return 503, {"message": "校园认证暂不可用，请稍后重新登录。"}


def make_handler(service, secret):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if not secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {secret}"):
                self.reply(403, {"message": "访问被拒绝。"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384:
                    raise ValueError
                data = json.loads(self.rfile.read(length))
            except ValueError:
                self.reply(400, {"message": "请求格式错误。"})
                return
            try:
                status, payload = service.dispatch(self.path, data)
            except Exception:
                # Never expose upstream exceptions, request bodies or credentials.
                status, payload = 503, {"message": "校园认证暂不可用，请重新登录。"}
            self.reply(status, payload)

        def reply(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


if __name__ == "__main__":
    secret = os.environ.get("LAB_AUTH_SECRET")
    if not secret:
        raise SystemExit("Set LAB_AUTH_SECRET before starting the authentication adapter.")
    service = AuthService()
    server = ThreadingHTTPServer(("127.0.0.1", 8081), make_handler(service, secret))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.close()
