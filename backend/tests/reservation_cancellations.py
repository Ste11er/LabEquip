"""PB-07 cancellation, release, ownership and transactional use-registration checks."""

from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import threading
import time


def check_cancellations(student, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-qAtc', statement], text=True).strip()

    day = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+10")
    past = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date-1")
    student_id = student.request('/me')[1]['user']['id']
    teacher = type(student)()
    teacher.request('/local/login',{'account':'teacher-a','password':'Teacher-päss-42'})
    teacher_id = teacher.request('/me')[1]['user']['id']
    other = type(student)()
    other.request('/student/login',{'account':'other','password':'test-only'})
    admin = type(student)()
    admin.request('/local/login',{'account':'admin-none','password':'Admin-pass-44'})
    lab = sql("INSERT INTO laboratories(code,name) VALUES ('CANCEL-LAB','取消测试实验室') RETURNING id")
    devices = [sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES ('CANCEL-E{i}','取消测试设备{i}',{lab}) RETURNING id") for i in (1,2)]
    sql(f"INSERT INTO laboratory_openings VALUES ({lab},'{day}',0,1440)")
    for device in devices:
        sql(f"INSERT INTO equipment_openings VALUES ({device},'{day}',0,1440)")
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES ({lab},{student_id})")

    def create(start, end, kind='equipment', owner_column='student_id', owner=student_id, date=day):
        target = devices[0] if kind=='equipment' else lab
        column = 'equipment_id' if kind=='equipment' else 'laboratory_id'
        return sql(f"INSERT INTO reservations({column},{owner_column},booking_date,start_minute,end_minute) VALUES ({target},{owner},'{date}',{start},{end}) RETURNING id")

    def cancel(booking, client=student, body=None):
        return client.request(f'/api/reservations/{booking}/cancel',{} if body is None else body)

    def record(booking, client=student):
        status, payload, _ = client.request('/api/reservations/'+booking)
        assert status == 200, payload
        return payload['reservation']

    booking = create(540,600)
    assert record(booking)['can_cancel']
    for client, expected in [(type(student)(),401),(admin,403),(teacher,404),(other,404)]:
        assert cancel(booking,client)[0] == expected
    assert record(booking)['status'] == 'confirmed'
    status, receipt, headers = cancel(booking,body={'reason':'  实验计划调整  ','student_id':'999','role':'administrator'})
    assert status == 200 and receipt['reservation']==dict(id=booking,status='cancelled'), receipt
    assert headers['Cache-Control']=='no-store'
    changed = record(booking)
    assert not changed['can_cancel'] and changed['status']=='cancelled'
    assert changed['cancellation']['source']=='user' and changed['cancellation']['reason']=='实验计划调整'
    assert changed['cancellation']['cancelled_at'] is not None
    assert cancel(booking,body={'reason':'不得改写原原因'})[0]==200
    assert record(booking)['cancellation']==changed['cancellation']
    assert booking not in {n['reservation_id'] for n in student.request('/api/reservations/me')[1]['notifications']}
    assert other.request('/api/reservations/'+booking)[0] == 404
    # Releasing a single device also permits a previously conflicting whole-room booking.
    released_room = create(540,600,'laboratory')
    assert record(released_room)['can_cancel']
    assert cancel(released_room)[0] == 200
    for device in devices:
        states = student.request(f'/api/resources/equipment/{device}?date={day}')[1]['slots']
        assert all(states[i]['status']=='free' for i in (18,19))
        status, payload, _ = student.request('/api/reservations/equipment',dict(equipment_id=device,date=day,start_minute=540,end_minute=600))
        assert status == 201, payload
        assert cancel(payload['reservation']['id'])[0] == 200
    teacher_booking = create(600,630,owner_column='local_account_id',owner=teacher_id)
    assert cancel(teacher_booking)[0] == 404
    assert cancel(teacher_booking,teacher)[0]==200
    assert record(teacher_booking,teacher)['cancellation']['reason']=='本人取消预约'
    print('PASS PB-07 owner-only device/room cancellation, retained metadata, idempotence, teacher/student isolation and full room occupancy release/rebooking')

    started = create(630,660,date=past)
    assert not record(started)['can_cancel'] and '开始时间' in record(started)['cancellation_block_reason']
    assert cancel(started)[0] == 409 and record(started)['status']=='confirmed'
    registered = create(660,690)
    sql(f'INSERT INTO usage_records(reservation_id) VALUES ({registered})')
    assert not record(registered)['can_cancel'] and '登记使用' in record(registered)['cancellation_block_reason']
    assert cancel(registered)[0] == 409 and record(registered)['status']=='confirmed'
    direct = subprocess.run(psql+['-c',f"UPDATE reservations SET status='cancelled' WHERE id={registered}"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    assert direct.returncode != 0
    for invalid in ['bad-id','-1','9'*19]:
        assert cancel(invalid)[0] == 400
    assert cancel('999999')[0] == 404
    for body in [[],{'reason':123}]:
        assert student.request(f'/api/reservations/{started}/cancel',body)[0]==400
    lost_admission = create(690,720)
    sql(f'DELETE FROM laboratory_admissions WHERE laboratory_id={lab} AND student_id={student_id}')
    assert cancel(lost_admission)[0] == 200
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES ({lab},{student_id})")
    system_cancelled = create(720,750)
    sql(f"UPDATE reservations SET status='cancelled',cancellation_source='system',cancellation_reason='故障停用',cancelled_at='2026-11-01T02:00:00+00' WHERE id={system_cancelled}")
    before = record(system_cancelled)['cancellation']
    assert cancel(system_cancelled)[0] == 200
    assert record(system_cancelled)['cancellation']==before
    print('PASS PB-07 started/registered-use denial, DB use/cancel invariant, invalid input, lost admission cancellation and preservation of system cancellation')

    repeated = create(750,780)
    barrier = threading.Barrier(2)
    def repeat(reason):
        client = type(student)()
        assert client.request('/student/login',{'account':'good','password':'test-only'})[0]==200
        barrier.wait(timeout=5)
        return cancel(repeated,client,{'reason':reason})
    with ThreadPoolExecutor(2) as pool:
        futures=[pool.submit(repeat,reason) for reason in ('并发原因甲','并发原因乙')]
        results=[f.result(timeout=15) for f in futures]
    assert [r[0] for r in results]==[200,200]
    assert sum('无需重复' in r[1]['message'] for r in results)==1
    assert record(repeated)['cancellation']['reason'] in ('并发原因甲','并发原因乙')

    def wait_for(query):
        for _ in range(100):
            if int(sql(query) or 0): return
            time.sleep(.02)
        raise AssertionError('Expected transaction lock wait was not observed')

    # A committed use registration wins over a cancellation already waiting on it.
    used_race = create(780,810)
    holder=subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
    try:
        holder.stdin.write(f"BEGIN; INSERT INTO usage_records(reservation_id) VALUES ({used_race}); SELECT 'USE_READY';\n")
        holder.stdin.flush()
        while holder.stdout.readline().strip()!='USE_READY':
            if holder.poll() is not None: raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(cancel,used_race)
            try:
                wait_for("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%cancel_reservation%'")
            finally:
                holder.communicate('COMMIT;\n',timeout=10)
            assert future.result(timeout=15)[0]==409
    finally:
        if holder.poll() is None: holder.kill(); holder.communicate(timeout=5)

    # Cancel first: new booking waits for release; registering the old reservation fails.
    cancelled_race=create(810,840)
    holder=subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
    usage=None
    try:
        holder.stdin.write(f"BEGIN; SELECT http_status FROM cancel_reservation({cancelled_race},'student',{student_id},'并发取消'); SELECT 'CANCEL_READY';\n")
        holder.stdin.flush()
        while holder.stdout.readline().strip()!='CANCEL_READY':
            if holder.poll() is not None: raise RuntimeError(holder.stderr.read())
        usage=subprocess.Popen(psql+['-c',f'INSERT INTO usage_records(reservation_id) VALUES ({cancelled_race})'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                               env=dict(os.environ,PGAPPNAME='pb07-usage-waiter'),text=True)
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(student.request,'/api/reservations/equipment',dict(equipment_id=devices[0],date=day,start_minute=810,end_minute=840))
            try:
                wait_for("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%book_equipment%'")
                wait_for("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND application_name='pb07-usage-waiter'")
            finally:
                holder.communicate('COMMIT;\n',timeout=10)
            assert future.result(timeout=15)[0]==201
        usage.communicate(timeout=10)
        assert usage.returncode != 0
        assert sql(f'SELECT count(*) FROM usage_records WHERE reservation_id={cancelled_race}')=='0'
    finally:
        for process in [holder,usage]:
            if process is not None and process.poll() is None: process.kill(); process.communicate(timeout=5)
    print('PASS PB-07 concurrent duplicate cancellation, use-registration wins, cancellation wins, and waiting rebooking sees released occupancy')

    failure=create(840,870)
    sql('ALTER TABLE usage_records RENAME TO usage_records_unavailable')
    try:
        assert cancel(failure)[0]==503
    finally:
        sql('ALTER TABLE usage_records_unavailable RENAME TO usage_records')
    assert record(failure)['status']=='confirmed' and record(failure)['cancellation'] is None
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={teacher_id}")
    try:
        assert cancel(teacher_booking,teacher)[0]==403
    finally:
        sql(f"UPDATE local_accounts SET role='teacher' WHERE id={teacher_id}")
    print('PASS PB-07 failed DB transaction leaves confirmation intact; current teacher identity is checked')
