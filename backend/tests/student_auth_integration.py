"""Isolated PostgreSQL + real C++ HTTP routes + test CAS. No campus requests."""

import http.cookiejar
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "auth-adapter"))
from service import AuthService, ThreadingHTTPServer, make_handler
from test_service import FakeCAS


class Browser:
    def __init__(self):
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                 urllib.request.HTTPCookieProcessor(self.cookies))

    def request(self, path, body=None, cookie=None):
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        request = urllib.request.Request("http://127.0.0.1:8080/api/auth" + path,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers=headers)
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        return response.status, json.loads(response.read()), response.headers


def run():
    # Refuse to share a port with an existing developer service.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 8080))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        pg_port = probe.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="lab-auth-test-") as temp:
        directory = Path(temp)
        data = directory / "pg"
        subprocess.run(["initdb", "-D", str(data), "-A", "trust", "--no-locale", "-E", "UTF8"],
                       check=True, stdout=subprocess.DEVNULL)
        adapter = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(AuthService(FakeCAS), "test-secret"))
        thread = threading.Thread(target=adapter.serve_forever, daemon=True)
        thread.start()
        backend = None
        with open(directory / "postgres.log", "w") as pglog, open(directory / "backend.log", "w") as applog:
            pg = subprocess.Popen(["postgres", "-D", str(data), "-h", "127.0.0.1", "-p", str(pg_port),
                                   "-k", temp], stdout=pglog, stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    if subprocess.run(["pg_isready", "-h", "127.0.0.1", "-p", str(pg_port)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                        break
                    time.sleep(0.05)
                else:
                    raise RuntimeError("Temporary PostgreSQL did not start")
                psql = ["psql", "-h", "127.0.0.1", "-p", str(pg_port), "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
                subprocess.run(psql + ["-f", str(ROOT / "database/schema.sql")], check=True, stdout=subprocess.DEVNULL)
                env = dict(os.environ, LAB_AUTH_SECRET="test-secret",
                           LAB_DATABASE_URL=f"host=127.0.0.1 port={pg_port} dbname=postgres",
                           LAB_AUTH_ADAPTER_URL=f"http://127.0.0.1:{adapter.server_port}")
                backend = subprocess.Popen([str(ROOT / "backend/build/dev/lab_backend")], env=env,
                                           stdout=applog, stderr=subprocess.STDOUT)
                browser = Browser()
                for _ in range(100):
                    if backend.poll() is not None:
                        raise RuntimeError("Backend exited: " + (directory / "backend.log").read_text())
                    try:
                        assert browser.request("/me")[0] == 401
                        break
                    except OSError:
                        time.sleep(0.05)
                else:
                    raise RuntimeError("Backend did not start")

                def login(account, client=browser):
                    return client.request("/student/login", {"account": account, "password": "not-a-real-password"})

                status, result, headers = login("good")
                assert status == 200 and result["user"]["role"] == "student", result
                student_id = result["user"]["id"]
                assert "HttpOnly" in headers.get("Set-Cookie", "")
                assert "SameSite=Strict" in headers.get("Set-Cookie", "")
                assert browser.request("/me")[1]["user"]["id"] == student_id
                old_cookie = "; ".join(f"{c.name}={c.value}" for c in browser.cookies)
                assert browser.request("/logout", {})[0] == 200
                assert Browser().request("/me", cookie=old_cookie)[0] == 401
                assert browser.request("/me")[0] == 401
                assert login("good")[1]["user"]["id"] == student_id
                print("PASS direct login, persistent identity upsert, HttpOnly/SameSite cookie, session reload and logout replay")

                for account, expected in [("bad", 401), ("down", 503), ("staff", 403)]:
                    assert login(account)[0] == expected
                    assert browser.request("/me")[0] == 401
                assert browser.request("/student/login", [])[0] == 400
                print("PASS invalid credentials, unavailable upstream, non-student and malformed input never authenticate")

                _, pending, _ = login("sms")
                assert pending["status"] == "mfa_required" and "challenge" not in pending
                assert browser.request("/me")[0] == 401
                assert Browser().request("/student/verify", {"code": "123456"})[0] == 400
                assert browser.request("/student/verify", {"code": "wrong"})[0] == 401
                assert browser.request("/me")[0] == 401
                login("sms")
                assert browser.request("/student/verify", {"code": "123456"})[1]["user"]["id"] == student_id
                assert browser.request("/student/verify", {"code": "123456"})[0] == 400
                print("PASS SMS challenge is session-bound, pending is unauthenticated, wrong code/replay rejected")

                subprocess.run(psql + ["-c", "DROP TABLE students"], check=True, stdout=subprocess.DEVNULL)
                assert login("good")[0] == 503
                assert browser.request("/me")[0] == 401
                print("PASS failed local identity write never creates an authenticated session")
            finally:
                if backend:
                    backend.terminate()
                    backend.wait(timeout=10)
                adapter.shutdown()
                adapter.server_close()
                thread.join(timeout=5)
                if pg.poll() is None:
                    subprocess.run(["pg_ctl", "-D", str(data), "-m", "fast", "stop"],
                                   check=True, stdout=subprocess.DEVNULL)
                pg.wait(timeout=10)


if __name__ == "__main__":
    run()
