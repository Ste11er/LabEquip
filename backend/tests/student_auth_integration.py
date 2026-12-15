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
sys.path.insert(0, str(ROOT / "database"))
from create_local_account import provision_sql
from resource_queries import check_resources
from resource_details import check_resource_details
from equipment_reservations import check_equipment_reservations
from my_reservations import check_my_reservations
from reservation_cancellations import check_cancellations
from resource_archives import check_archives
from resource_conditions import check_conditions
from laboratory_reservations import check_laboratory_reservations
from managed_reservations import check_managed_reservations
from usage_registration import check_usage_registration
from usage_handover import check_usage_handover
from usage_acceptance import check_usage_acceptance
from resource_faults import check_resource_faults
from resource_repairs import check_resource_repairs
from resource_history import check_resource_history


class Browser:
    def __init__(self):
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                 urllib.request.HTTPCookieProcessor(self.cookies))

    def request(self, path, body=None, cookie=None):
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        route = path if path.startswith('/api/') else '/api/auth' + path
        request = urllib.request.Request("http://127.0.0.1:8080" + route,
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
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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
                # Upgrade the laboratories table from the PB-02 schema without losing rows.
                subprocess.run(psql + ['-c', "CREATE TABLE laboratories (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL); INSERT INTO laboratories(code,name) VALUES ('LAB-A','实验室甲'),('LAB-B','实验室乙')"],
                               check=True, stdout=subprocess.DEVNULL)
                subprocess.run(psql + ["-f", str(ROOT / "database/schema.sql")], check=True, stdout=subprocess.DEVNULL)
                for account, name, role, password, labs in [
                    ('teacher-a', '测试教师', 'teacher', 'Teacher-päss-42', []),
                    ('admin-a', '管理员甲', 'administrator', 'Admin-pass-42', ['LAB-A']),
                    ('admin-b', '管理员乙', 'administrator', 'Admin-pass-43', ['LAB-B']),
                    ('admin-none', '未分配管理员', 'administrator', 'Admin-pass-44', []),
                    ('platform-a', '平台管理员', 'platform_administrator', 'Platform-pass-42', []),
                    ('long-password', '长密码教师', 'teacher', 'Long-' + 'x' * 80 + '-end', []),
                ]:
                    subprocess.run(psql, input=provision_sql(account,name,role,password,labs), text=True,
                                   check=True, stdout=subprocess.DEVNULL)
                failed = subprocess.run(psql, input=provision_sql('bad-lab', '失败账号', 'administrator',
                                                                 'temporary-password', ['MISSING']),
                                        text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                assert failed.returncode != 0
                assert subprocess.check_output(psql + ['-Atc', "SELECT count(*) FROM local_accounts WHERE account='bad-lab'"], text=True).strip() == '0'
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

                def local_login(account='teacher-a', password='Teacher-päss-42', client=browser, **extra):
                    return client.request('/local/login', dict(account=account, password=password, **extra))

                status, result, _ = local_login(role='administrator', managed_labs=['LAB-B'])
                assert status == 200 and result['user']['role'] == 'teacher', result
                assert result['user']['account'] == 'teacher-a' and 'campus_id' not in result['user']
                assert 'password' not in str(result)
                assert browser.request('/me')[1]['user']['role'] == 'teacher'
                assert browser.request('/api/admin/labs')[0] == 403
                for account, password in [('teacher-a','wrong-password'),('unknown','password'),('20240001','password')]:
                    assert local_login(account,password)[0] == 401
                    assert browser.request('/me')[0] == 401
                assert browser.request('/local/login', [])[0] == 400
                assert browser.request('/local/login', {'account': 'teacher-a', 'password': 'x' * 1025})[0] == 400
                assert local_login('long-password','Long-' + 'x' * 80 + '-end')[0] == 200
                assert local_login('long-password','Long-' + 'x' * 80 + '-different')[0] == 401
                print('PASS Python-created salted passwords verify in C++; Unicode/long passwords, forged roles and invalid input checked')

                assert local_login('admin-a', 'Admin-pass-42')[1]['user']['role'] == 'administrator'
                status, payload, _ = browser.request('/api/admin/labs')
                assert status == 200 and [lab['code'] for lab in payload['laboratories']] == ['LAB-A']
                lab_a = payload['laboratories'][0]['id']
                lab_b = subprocess.check_output(psql + ['-Atc', "SELECT id FROM laboratories WHERE code='LAB-B'"], text=True).strip()
                assert browser.request('/api/admin/labs/' + lab_a)[0] == 200
                assert browser.request('/api/admin/labs/' + lab_b)[0] == 403
                assert browser.request('/api/admin/labs/not-an-id')[0] == 400
                assert Browser().request('/api/admin/labs')[0] == 401
                student_browser = Browser()
                assert login('good', student_browser)[0] == 200
                assert student_browser.request('/api/admin/labs')[0] == 403
                assert local_login('admin-b','Admin-pass-43')[0] == 200
                assert [lab['code'] for lab in browser.request('/api/admin/labs')[1]['laboratories']] == ['LAB-B']
                assert browser.request('/api/admin/labs/' + lab_a)[0] == 403
                assert local_login('admin-none', 'Admin-pass-44')[0] == 200
                assert browser.request('/api/admin/labs')[1]['laboratories'] == []
                assert browser.request('/api/admin/labs/' + lab_a)[0] == 403
                print('PASS administrator listing/detail enforced by live DB membership; teacher/student/anonymous/other-admin denied')

                assert local_login('admin-a','Admin-pass-42')[0] == 200
                subprocess.run(psql + ['-c', "DELETE FROM administrator_labs WHERE account_id=(SELECT id FROM local_accounts WHERE account='admin-a')"],
                               check=True, stdout=subprocess.DEVNULL)
                assert browser.request('/api/admin/labs/' + lab_a)[0] == 403
                assert browser.request('/api/admin/labs')[1]['laboratories'] == []
                old_cookie = '; '.join(f'{c.name}={c.value}' for c in browser.cookies)
                assert browser.request('/logout', {})[0] == 200
                assert Browser().request('/me', cookie=old_cookie)[0] == 401
                assert Browser().request('/api/admin/labs', cookie=old_cookie)[0] == 401
                login('sms')
                pending_clients = [client for client in FakeCAS.instances if not client.closed.is_set()]
                assert pending_clients
                assert local_login()[0] == 200
                assert browser.request('/student/verify', {'code':'123456'})[0] == 400
                assert pending_clients[-1].closed.wait(2)
                assert local_login()[0] == 200
                assert login('good')[1]['user']['role'] == 'student'
                print('PASS membership revocation, staff logout replay and student/local identity switching')

                check_resources(browser, student_browser, psql)
                check_resource_details(student_browser, psql)
                check_equipment_reservations(student_browser, psql)
                check_my_reservations(student_browser, psql)
                check_cancellations(student_browser, psql)
                check_archives(student_browser, psql)
                check_conditions(student_browser, psql)
                check_laboratory_reservations(student_browser, psql)
                check_managed_reservations(student_browser, psql)
                check_usage_registration(student_browser, psql)
                check_usage_handover(student_browser, psql)
                check_usage_acceptance(student_browser, psql)
                check_resource_faults(student_browser, psql)
                check_resource_repairs(student_browser, psql)
                check_resource_history(student_browser, psql)

                subprocess.run(psql + ['-c', 'DROP TABLE fault_repairs; DROP TABLE fault_events; DROP TABLE fault_reservation_impacts; DROP TABLE fault_attachments; DROP TABLE resource_faults'], check=True, stdout=subprocess.DEVNULL)
                subprocess.run(psql + ["-c", "DROP TABLE usage_review_events; DROP TABLE usage_rectifications; DROP TABLE usage_attachments; DROP TABLE usage_checklists; DROP TABLE resource_archive_history; DROP TABLE usage_records"], check=True, stdout=subprocess.DEVNULL)
                subprocess.run(psql + ["-c", "DROP TABLE laboratory_admissions; DROP TABLE equipment_qualifications"], check=True, stdout=subprocess.DEVNULL)
                subprocess.run(psql + ["-c", "DROP TABLE reservations"], check=True, stdout=subprocess.DEVNULL)
                subprocess.run(psql + ["-c", "DROP TABLE students"], check=True, stdout=subprocess.DEVNULL)
                assert login("good")[0] == 503
                assert browser.request("/me")[0] == 401
                print("PASS failed local identity write never creates an authenticated session")
                adapter.shutdown()
                assert local_login()[0] == 200
                subprocess.run(psql + ['-c', 'DROP TABLE administrator_labs; DROP TABLE local_accounts'],
                               check=True, stdout=subprocess.DEVNULL)
                assert local_login()[0] == 503
                assert browser.request('/me')[0] == 401
                print('PASS local login independent of CAS adapter; DB failure does not create local login state')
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
