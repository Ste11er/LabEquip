"""T-015 usage registration against HTTP routes and PostgreSQL transactions."""

from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time


def check_usage_registration(student, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-Atc', statement], text=True).strip()

    teacher = type(student)()
    assert teacher.request('/local/login', {'account': 'teacher-a', 'password': 'Teacher-päss-42'})[0] == 200
    other = type(student)()
    assert other.request('/student/login', {'account': 'other', 'password': 'test-only'})[0] == 200
    admin = type(student)()
    assert admin.request('/local/login', {'account': 'admin-a', 'password': 'Admin-pass-42'})[0] == 200
    owner = student.request('/me')[1]['user']
    member = teacher.request('/me')[1]['user']
    sid, tid = owner['id'], member['id']
    person = {'role': 'student', 'id': sid}
    teacher_person = {'role': 'teacher', 'id': tid}
    admin_id = sql("SELECT id FROM local_accounts WHERE account='admin-a'")
    category = sql("INSERT INTO equipment_categories(code,name) VALUES('USAGE-CAT','操作培训类别') RETURNING id").splitlines()[0]
    sequence = 0

    def booking(kind='equipment', days=0, teacher_owner=False, participants=None):
        nonlocal sequence
        sequence += 1
        lab = sql(f"INSERT INTO laboratories(code,name) VALUES('USAGE-{sequence}','使用登记实验室') RETURNING id").splitlines()[0]
        device = sql(f"INSERT INTO equipment(code,name,laboratory_id,qualification_requirement,category_id) VALUES('USAGE-E{sequence}','培训设备',{lab},'须培训',{category}) RETURNING id").splitlines()[0]
        sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES({lab},{sid}); INSERT INTO laboratory_admissions(laboratory_id,local_account_id) VALUES({lab},{tid}); INSERT INTO administrator_labs VALUES({admin_id},{lab})")
        people = json.dumps(participants if participants is not None else [teacher_person])
        target = 'equipment_id' if kind == 'equipment' else 'laboratory_id'
        target_id = device if kind == 'equipment' else lab
        identity = 'local_account_id' if teacher_owner else 'student_id'
        user_id = tid if teacher_owner else sid
        reservation = sql(f"INSERT INTO reservations({target},{identity},booking_date,start_minute,end_minute,participants) VALUES({target_id},{user_id},(now() AT TIME ZONE 'Asia/Shanghai')::date+({days}),0,1440,'{people}'::jsonb) RETURNING id").splitlines()[0]
        return {'id': reservation, 'lab': lab, 'equipment': device}

    def path(record):
        return '/api/reservations/' + record['id'] + '/usage'

    def payload(record, operator=None):
        return {'confirmed': True, 'participants': [], 'operators': [dict(operator or person, equipment_id=record['equipment'])]}

    def qualify(record, role='student', user_id=sid):
        column = 'student_id' if role == 'student' else 'local_account_id'
        sql(f"INSERT INTO equipment_qualifications(equipment_id,{column}) VALUES({record['equipment']},{user_id})")

    record = booking()
    assert type(student)().request(path(record), payload(record))[0] == 401
    assert admin.request(path(record), payload(record))[0] == 403
    assert other.request(path(record), payload(record))[0] == 404
    assert teacher.request(path(record))[0] == 404
    assert student.request('/api/reservations/bad/usage', {})[0] == 400
    assert student.request('/api/reservations/999999999/usage', {'confirmed': True, 'participants': [], 'operators': []})[0] == 404
    assert student.request(path(record))[1]['usage'] is None
    assert student.request(path(record), payload(record))[0] == 403
    qualify(record)
    for flag in (None, False, 'true', 1):
        unconfirmed=payload(record)
        if flag is None:
            del unconfirmed['confirmed']
        else:
            unconfirmed['confirmed']=flag
        status, denied, _ = student.request(path(record), unconfirmed)
        assert status == 400 and '核对' in denied['message'], denied
    assert student.request(path(record))[1]['usage'] is None
    for body in [[], {}, {'participants': {}, 'operators': []}, {'participants': [], 'operators': {}},
                 {'participants': [], 'operators': [], 'started_at': 1},
                 {'confirmed': True, 'participants': [person], 'operators': []},
                 {'confirmed': True, 'participants': [], 'operators': ['invalid']},
                 {'confirmed': True, 'participants': [dict(person, id=1)], 'operators': []},
                 {'confirmed': True, 'participants': [], 'operators': [dict(person, equipment_id=True)]},
                 dict(payload(record), started_at='2026-02-30 12:00:00'),
                 dict(payload(record), started_at='invalid')]:
        assert student.request(path(record), body)[0] == 400, body
    future_time = sql("SELECT to_char((clock_timestamp() AT TIME ZONE 'Asia/Shanghai')+interval '1 day','YYYY-MM-DD HH24:MI:SS')")
    assert student.request(path(record), dict(payload(record), started_at=future_time))[0] == 400
    assert sql(f"SELECT count(*) FROM usage_records WHERE reservation_id={record['id']}") == '0'
    actual = sql("SELECT to_char(clock_timestamp() AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')")
    body = dict(payload(record), started_at=actual, recorded_by={'id': '999', 'name': '伪造'})
    body['participants'] = [dict(person, name='伪造姓名'), person]
    status, receipt, headers = student.request(path(record), body)
    assert status == 201, receipt
    usage = receipt['usage']
    expected = dict(person, account=owner['campus_id'], name=owner['name'])
    assert usage['recorded_by'] == expected and usage['participants'] == [expected]
    assert usage['started_at'] == actual and usage['recorded_at']
    assert usage['operators'] == [dict(expected, equipment_id=record['equipment'], equipment_code='USAGE-E1', equipment_name='培训设备')]
    assert headers['Cache-Control'] == 'no-store' and receipt['timezone'] == 'Asia/Shanghai'
    assert student.request(path(record))[1]['usage'] == usage
    assert student.request(path(record), payload(record))[0] == 409
    assert student.request(path(record))[1]['usage'] == usage
    assert other.request(path(record))[0] == 404
    assert student.request('/api/reservations/' + record['id'] + '/cancel', {})[0] == 409
    print('PASS T-015 ownership, typed identity, canonical snapshots, actual time, privacy, duplicate prevention and cancellation protection')
    print('PASS T-036 valid booking stays unused until explicit confirmation')

    room = booking('laboratory')
    room_scope=student.request(path(room))[1]['resources']
    assert {r['id'] for r in room_scope if r['type']=='equipment'} == {room['equipment']}
    assert not [r for r in student.request(f"/api/resources?lab_id={room['lab']}")[1]['resources'] if r['type']=='equipment']
    room_body = {'confirmed': True, 'participants': [teacher_person], 'operators': [dict(teacher_person, equipment_id=room['equipment'])]}
    qualify(room)
    assert student.request(path(room), room_body)[0] == 403  # Owner qualification is not transferable.
    assert student.request(path(room), dict(room_body, participants=[]))[0] == 403
    assert student.request(path(room), dict(room_body, participants=[{'role': 'student', 'id': other.request('/me')[1]['user']['id']}]))[0] == 403
    assert student.request(path(room), {'confirmed': True, 'participants': [], 'operators': [dict(person, equipment_id=record['equipment'])]})[0] == 403
    sql(f"DELETE FROM equipment_qualifications WHERE equipment_id={room['equipment']} AND student_id={sid}")
    sql(f"INSERT INTO equipment_qualifications(category_id,local_account_id,laboratory_id) VALUES({category},{tid},{room['lab']})")
    status, receipt, _ = student.request(path(room), room_body)
    assert status == 201, receipt
    assert len(receipt['usage']['participants']) == 2
    assert receipt['usage']['operators'][0]['role'] == 'teacher'
    assert receipt['usage']['operators'][0]['id'] == tid
    assert receipt['usage']['operators'][0]['name'] == member['name']
    outside_scope = booking('laboratory')
    outside_body = dict(room_body,operators=[dict(teacher_person,equipment_id=outside_scope['equipment'])])
    assert student.request(path(outside_scope),outside_body)[0] == 403
    plain_room = booking('laboratory')
    assert student.request(path(plain_room), {'confirmed': True, 'participants': [], 'operators': []})[0] == 201
    teacher_booking = booking(teacher_owner=True, participants=[])
    sql(f"INSERT INTO equipment_qualifications(category_id,local_account_id,laboratory_id) VALUES({category},{tid},{teacher_booking['lab']})")
    assert teacher.request(path(teacher_booking), payload(teacher_booking, teacher_person))[0] == 201
    print('PASS T-015 room attendance, per-operator device/category qualifications, reserved scope and teacher usage')

    for state in ('future', 'expired', 'cancelled', 'lab_disabled', 'device_disabled', 'admission_revoked', 'teacher_role_changed'):
        candidate = booking(days=1 if state == 'future' else -1 if state == 'expired' else 0, teacher_owner=state == 'teacher_role_changed')
        qualify(candidate)
        if state == 'cancelled': sql(f"UPDATE reservations SET status='cancelled' WHERE id={candidate['id']}")
        if state == 'lab_disabled': sql(f"UPDATE laboratories SET status='disabled' WHERE id={candidate['lab']}")
        if state == 'device_disabled': sql(f"UPDATE equipment SET status='disabled' WHERE id={candidate['equipment']}")
        if state == 'admission_revoked': sql(f"DELETE FROM laboratory_admissions WHERE laboratory_id={candidate['lab']} AND student_id={sid}")
        if state == 'teacher_role_changed': sql(f"UPDATE local_accounts SET role='administrator' WHERE id={tid}")
        try:
            client = teacher if state == 'teacher_role_changed' else student
            expected_status = 403 if state in ('admission_revoked', 'teacher_role_changed') else 409
            assert client.request(path(candidate), payload(candidate, teacher_person if state == 'teacher_role_changed' else person))[0] == expected_status, state
            assert sql(f"SELECT count(*) FROM usage_records WHERE reservation_id={candidate['id']}") == '0'
        finally:
            if state == 'teacher_role_changed': sql(f"UPDATE local_accounts SET role='teacher' WHERE id={tid}")
    candidate = booking('laboratory')
    sql(f"DELETE FROM laboratory_admissions WHERE laboratory_id={candidate['lab']} AND local_account_id={tid}")
    assert student.request(path(candidate), {'confirmed': True, 'participants': [teacher_person], 'operators': []})[0] == 403
    assert student.request(path(candidate), {'confirmed': True, 'participants': [], 'operators': []})[0] == 201
    print('PASS T-015 cancelled/future/expired bookings, live resource status, attendance permissions and current teacher role')

    candidate = booking()
    qualify(candidate)
    second_browser = type(student)()
    assert second_browser.request('/student/login', {'account': 'good', 'password': 'test-only'})[0] == 200
    with ThreadPoolExecutor(2) as pool:
        responses = [pool.submit(client.request, path(candidate), payload(candidate)) for client in (student, second_browser)]
        assert sorted(response.result(timeout=10)[0] for response in responses) == [201, 409]
    assert sql(f"SELECT count(*) FROM usage_records WHERE reservation_id={candidate['id']}") == '1'

    candidate = booking()
    qualify(candidate)
    holder = subprocess.Popen(psql + ['-At'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        data = json.dumps({'person': person, 'type': 'admission', 'grant': False})
        holder.stdin.write(f"BEGIN; SELECT resource_conditions({admin_id},{candidate['lab']},'permission','{data}'); SELECT 'READY';\n")
        holder.stdin.flush()
        while holder.stdout.readline().strip() != 'READY':
            if holder.poll() is not None: raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(student.request, path(candidate), payload(candidate))
            for _ in range(100):
                if int(sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%start_reservation_usage%'") or 0): break
                time.sleep(.02)
            else: raise AssertionError('Usage registration did not wait for permission change')
            holder.communicate('COMMIT;\n', timeout=5)
            assert pending.result(timeout=10)[0] == 403
    finally:
        if holder.poll() is None: holder.kill(); holder.communicate(timeout=5)
    assert sql(f"SELECT count(*) FROM usage_records WHERE reservation_id={candidate['id']}") == '0'

    candidate = booking()
    qualify(candidate)
    sql('ALTER TABLE equipment_qualifications RENAME TO usage_qualifications_unavailable')
    try:
        assert student.request(path(candidate), payload(candidate))[0] == 503
    finally:
        sql('ALTER TABLE usage_qualifications_unavailable RENAME TO equipment_qualifications')
    assert sql(f"SELECT count(*) FROM usage_records WHERE reservation_id={candidate['id']}") == '0'
    print('PASS T-015 concurrent duplicate registration, authorization after lock wait and failed writes leave no usage record')
