"""PB-06 personal records and cancellation notifications through real HTTP routes."""

import json
import subprocess


def check_my_reservations(student, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-qAtc', statement], text=True).strip()

    tomorrow = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+1")
    yesterday = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date-1")
    student_id = student.request('/me')[1]['user']['id']
    teacher = type(student)()
    assert teacher.request('/local/login', {'account':'teacher-a','password':'Teacher-päss-42'})[0] == 200
    teacher_id = teacher.request('/me')[1]['user']['id']
    other = type(student)()
    assert other.request('/student/login', {'account':'other','password':'test-only'})[0] == 200
    other_id = other.request('/me')[1]['user']['id']
    assert other_id != student_id
    sql("INSERT INTO laboratories(code,name,location) VALUES ('MINE-LAB','个人记录实验室','实验楼 601')")
    lab = sql("SELECT id FROM laboratories WHERE code='MINE-LAB'")
    sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES ('MINE-EQ','个人查询设备',{lab})")
    device = sql("SELECT id FROM equipment WHERE code='MINE-EQ'")

    def create(kind, owner_column, owner, start, end, status='cancelled', source='NULL', reason='', date=tomorrow, timestamp="'2026-11-01T02:30:00+00'::timestamptz"):
        column, target = ('laboratory_id',lab) if kind=='laboratory' else ('equipment_id',device)
        return sql(f"INSERT INTO reservations({column},{owner_column},booking_date,start_minute,end_minute,status,cancellation_source,cancellation_reason,cancelled_at) "
                   f"VALUES({target},{owner},'{date}',{start},{end},'{status}',{source},'{reason}',{timestamp}) RETURNING id")

    own_confirmed = create('equipment','student_id',student_id,540,600,'confirmed',timestamp='NULL')
    teacher_confirmed = create('laboratory','local_account_id',teacher_id,600,660,'confirmed',timestamp='NULL')
    own_system = create('laboratory','student_id',student_id,690,720,source="'system'",reason='实验室临时关闭')
    own_user = create('equipment','student_id',student_id,720,750,source="'user'",reason='调整实验安排')
    own_admin = create('equipment','student_id',student_id,750,780,source="'administrator'",reason='管理员调整安排')
    legacy = create('equipment','student_id',student_id,780,810,timestamp='NULL')
    teacher_system = create('equipment','local_account_id',teacher_id,810,840,source="'system'",reason='教师专属故障通知')
    other_system = create('equipment','student_id',other_id,840,870,source="'system'",reason='另一学生专属取消通知')
    past = create('laboratory','student_id',student_id,630,660,'confirmed',date=yesterday,timestamp='NULL')

    def listing(client):
        status, payload, headers = client.request('/api/reservations/me')
        assert status == 200, payload
        assert headers['Cache-Control'] == 'no-store'
        assert payload['timezone'] == 'Asia/Shanghai'
        return payload

    payload = listing(student)
    expected = set(sql(f'SELECT id FROM reservations WHERE student_id={student_id}').splitlines())
    assert {item['id'] for item in payload['reservations']} == expected
    ordering = [(item['date'],item['start_minute'],int(item['id'])) for item in payload['reservations']]
    assert ordering == sorted(ordering,reverse=True)
    records = {item['id']:item for item in payload['reservations']}
    assert records[own_confirmed]['status'] == 'confirmed' and records[own_confirmed]['cancellation'] is None
    assert records[own_confirmed]['start_time'] == '09:00' and records[own_confirmed]['end_time'] == '10:00'
    assert records[own_confirmed]['resource']['type'] == 'equipment'
    assert records[own_system]['resource']['type'] == 'laboratory'
    assert records[own_confirmed]['resource']['laboratory']['id'] == lab
    assert records[own_confirmed]['resource']['location'] == '实验楼 601'
    assert records[past]['status'] == 'confirmed'  # Time passing does not invent a completed-use state.
    assert records[own_system]['cancellation'] == dict(source='system',reason='实验室临时关闭',cancelled_at='2026-11-01 10:30:00')
    assert records[own_user]['cancellation']['source'] == 'user'
    assert records[own_admin]['cancellation']['source'] == 'administrator'
    assert records[legacy]['cancellation'] == dict(source=None,reason='',cancelled_at=None)
    assert [n['reservation_id'] for n in payload['notifications']] == [own_system]
    assert payload['notifications'][0]['reason'] == '实验室临时关闭'
    assert '教师专属故障通知' not in json.dumps(payload,ensure_ascii=False)
    assert '另一学生专属取消通知' not in json.dumps(payload,ensure_ascii=False)
    assert all('student_id' not in item and 'local_account_id' not in item for item in records.values())
    status, detail, _ = student.request('/api/reservations/' + own_system)
    assert status == 200 and detail['reservation'] == records[own_system]
    teacher_payload = listing(teacher)
    assert teacher_confirmed in {r['id'] for r in teacher_payload['reservations']}
    assert [n['reservation_id'] for n in teacher_payload['notifications']] == [teacher_system]
    other_payload = listing(other)
    assert [r['id'] for r in other_payload['reservations']] == [other_system]
    print('PASS PB-06 own equipment/room records, time/status/reasons, missing legacy metadata, system-only notifications and Shanghai cancellation time')

    # Both query-string impersonation and guessing another owner’s record stay scoped.
    forged = student.request(f'/api/reservations/me?student_id={other_id}&local_account_id={teacher_id}&role=teacher')[1]
    assert forged == payload
    for client, foreign in [(student,teacher_confirmed),(teacher,own_confirmed),(student,other_system),(other,own_system)]:
        status, body, _ = client.request('/api/reservations/' + foreign)
        assert status == 404 and body == client.request('/api/reservations/999999')[1]
    assert type(student)().request('/api/reservations/me')[0] == 401
    assert type(student)().request('/api/reservations/' + own_system)[0] == 401
    for invalid in ['bad-id','-1','9'*19]:
        assert student.request('/api/reservations/' + invalid)[0] == 400
    admin = type(student)()
    admin.request('/local/login', {'account':'admin-none','password':'Admin-pass-44'})
    assert admin.request('/api/reservations/me')[0] == 403
    assert admin.request('/api/reservations/' + teacher_confirmed)[0] == 403
    empty_teacher = type(student)()
    empty_teacher.request('/local/login', {'account':'long-password','password':'Long-'+'x'*80+'-end'})
    assert listing(empty_teacher) == dict(timezone='Asia/Shanghai',reservations=[],notifications=[],overtime_notifications=[])
    old_cookie = '; '.join(f'{c.name}={c.value}' for c in other.cookies)
    other.request('/logout',{})
    assert type(student)().request('/api/reservations/me',cookie=old_cookie)[0] == 401
    print('PASS PB-06 teacher/student identity isolation, second-student privacy, foreign/nonexistent detail indistinguishability, forged query, empty records and logout')

    sql(f"UPDATE reservations SET status='cancelled',cancellation_source='system',cancellation_reason='设备故障停用',cancelled_at='2026-11-02T03:00:00+00' WHERE id={own_confirmed}")
    fresh = listing(student)
    assert own_confirmed in {n['reservation_id'] for n in fresh['notifications']}
    assert student.request('/api/reservations/' + own_confirmed)[1]['reservation']['cancellation']['reason'] == '设备故障停用'
    sql('ALTER TABLE reservations RENAME TO reservations_unavailable')
    try:
        assert student.request('/api/reservations/me')[0] == 503
        assert student.request('/api/reservations/' + own_confirmed)[0] == 503
    finally:
        sql('ALTER TABLE reservations_unavailable RENAME TO reservations')
    print('PASS PB-06 cancellation changes appear on refresh; database failure remains an error instead of empty records')
