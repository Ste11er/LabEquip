"""PB-05 acceptance checks against real PostgreSQL transactions and HTTP routes."""

from concurrent.futures import ThreadPoolExecutor
import subprocess
import threading
import time


def check_equipment_reservations(student, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-Atc', statement], text=True).strip()

    tomorrow = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date + 9")
    yesterday = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date - 1")
    student_id = student.request('/me')[1]['user']['id']
    teacher = type(student)()
    assert teacher.request('/local/login', {'account':'teacher-a','password':'Teacher-päss-42'})[0] == 200
    teacher_id = teacher.request('/me')[1]['user']['id']
    sql("INSERT INTO laboratories(code,name) VALUES ('BOOK-A','预约实验室'),('BOOK-B','其他实验室')")
    lab = sql("SELECT id FROM laboratories WHERE code='BOOK-A'")
    other_lab = sql("SELECT id FROM laboratories WHERE code='BOOK-B'")
    sql("INSERT INTO equipment_categories(code,name) VALUES ('BOOK-CAT','分析仪器'),('BOOK-OTHER','其他类别')")
    category = sql("SELECT id FROM equipment_categories WHERE code='BOOK-CAT'")
    other_category = sql("SELECT id FROM equipment_categories WHERE code='BOOK-OTHER'")
    sql(f"INSERT INTO equipment(code,name,laboratory_id,qualification_requirement,category_id) VALUES "
        f"('BOOK-E1','普通设备',{lab},'',NULL),('BOOK-E2','培训设备',{lab},'须完成培训',{category}),"
        f"('BOOK-E3','同类别设备',{lab},'须完成培训',{category}),"
        f"('BOOK-E4','其他类别设备',{lab},'须完成培训',{other_category}),"
        f"('BOOK-E5','其他实验室设备',{other_lab},'',NULL)")
    devices = {i:sql(f"SELECT id FROM equipment WHERE code='BOOK-E{i}'") for i in range(1,6)}
    sql(f"INSERT INTO laboratory_openings SELECT id,'{tomorrow}',540,720 FROM laboratories WHERE code LIKE 'BOOK-%'")
    sql(f"INSERT INTO laboratory_openings SELECT id,'{tomorrow}',780,1020 FROM laboratories WHERE code LIKE 'BOOK-%'")
    sql(f"INSERT INTO equipment_openings SELECT id,'{tomorrow}',600,720 FROM equipment WHERE code LIKE 'BOOK-%'")
    sql(f"INSERT INTO equipment_openings SELECT id,'{tomorrow}',780,990 FROM equipment WHERE code LIKE 'BOOK-%'")

    def book(device=1, start=600, end=630, client=student, **extra):
        body = dict(equipment_id=devices[device], date=tomorrow, start_minute=start, end_minute=end)
        body.update(extra)
        return client.request('/api/reservations/equipment',body)

    assert book(client=type(student)())[0] == 401
    admin = type(student)()
    admin.request('/local/login', {'account':'admin-none','password':'Admin-pass-44'})
    assert book(client=admin)[0] == 403
    assert book()[0] == 403
    sql(f"INSERT INTO equipment_qualifications(equipment_id,student_id) VALUES ({devices[2]},{student_id})")
    assert book(2)[0] == 403  # Equipment qualification does not replace laboratory admission.
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,local_account_id) VALUES ({lab},{teacher_id})")
    assert book()[0] == 403  # Local and student identity namespaces remain separate.
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES ({lab},{student_id})")
    status, payload, headers = book(role='administrator',student_id='999',local_account_id=teacher_id)
    assert status == 201 and payload['reservation']['status'] == 'confirmed', payload
    assert headers['Cache-Control'] == 'no-store'
    receipt = payload['reservation']
    assert receipt['equipment_id'] == devices[1] and receipt['date'] == tomorrow
    assert sql(f"SELECT student_id::text || ':' || COALESCE(local_account_id::text,'') FROM reservations WHERE id={receipt['id']}") == f'{student_id}:'
    assert book()[0] == 409
    assert book(start=630,end=660)[0] == 201
    assert book(5)[0] == 403
    assert book(2,start=660,end=690)[0] == 201
    assert book(3)[0] == 403
    sql(f"INSERT INTO equipment_qualifications(category_id,student_id,laboratory_id) VALUES ({category},{student_id},{lab})")
    assert book(3,start=960,end=990)[0] == 201
    assert book(4)[0] == 403
    assert book(2,start=630,end=660,client=teacher)[0] == 403  # Student grants do not pass to a teacher.
    sql(f"INSERT INTO equipment_qualifications(equipment_id,local_account_id) VALUES ({devices[2]},{teacher_id})")
    assert book(2,start=630,end=660,client=teacher)[0] == 201
    sql(f"DELETE FROM equipment_qualifications WHERE student_id={student_id}")
    assert book(2,start=660,end=690)[0] == 403
    sql(f"DELETE FROM laboratory_admissions WHERE student_id={student_id}")
    assert book(start=660,end=690)[0] == 403
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES ({lab},{student_id})")
    print('PASS PB-05 student/teacher automatic confirmation, session-owned identity, independent admission/qualification, specific/category grants, revocation and admin denial')

    for extra in [dict(date=yesterday),dict(date='2030-02-29'),dict(date=''),dict(start_minute=-30),
                  dict(start_minute=601),dict(end_minute=1470),dict(end_minute=600),
                  dict(end_minute='630'),dict(start_minute=True),dict(equipment_id='bad')]:
        assert book(**extra)[0] == 400, extra
    assert book(equipment_id='999999')[0] == 404
    assert student.request('/api/reservations/equipment',[])[0] == 400
    assert book(start=540,end=570)[0] == 409  # Lab open, equipment not open.
    assert book(start=990,end=1020)[0] == 409  # Equipment closing boundary.
    assert book(start=690,end=810)[0] == 409  # Cannot cross the midday opening gap.
    sql(f"UPDATE laboratories SET status='disabled' WHERE id={lab}")
    assert book(start=660,end=690)[0] == 409
    sql(f"UPDATE laboratories SET status='active' WHERE id={lab}")
    sql(f"UPDATE equipment SET status='disabled' WHERE id={devices[1]}")
    assert book(start=660,end=690)[0] == 409
    sql(f"UPDATE equipment SET status='active' WHERE id={devices[1]}")
    sql(f"INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute) VALUES ({lab},{student_id},'{tomorrow}',690,720)")
    assert book(start=690,end=720)[0] == 409
    room = subprocess.run(psql + ['-c',f"INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute) VALUES ({lab},{student_id},'{tomorrow}',600,630)"],
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    assert room.returncode != 0
    sql(f"INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute,status) VALUES ({lab},{student_id},'{tomorrow}',780,810,'cancelled')")
    assert book(start=780,end=810)[0] == 201
    assert book(3,start=780,end=810,client=teacher)[0] == 403  # No borrowed qualification.
    assert book(start=810,end=840,client=teacher)[0] == 201
    sql(f"UPDATE reservations SET status='cancelled' WHERE equipment_id={devices[1]} AND booking_date='{tomorrow}' AND start_minute=810")
    assert book(start=810,end=840)[0] == 201
    sql(f"INSERT INTO laboratory_openings VALUES ({lab},'{tomorrow}',1410,1440)")
    sql(f"INSERT INTO equipment_openings VALUES ({devices[1]},'{tomorrow}',1410,1440)")
    assert book(start=1410,end=1440)[0] == 201
    print('PASS PB-05 invalid/past/cross-day ranges, opening gaps, shutdown, device/whole-room conflicts, cancellation release and midnight boundary')

    barrier = threading.Barrier(2)
    def contender(client, start, end):
        barrier.wait(timeout=5)
        return book(start=start,end=end,client=client)[0]
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(contender,client,840,870) for client in [student,teacher]]
        assert sorted(f.result(timeout=15) for f in futures) == [201,409]
    assert sql(f"SELECT count(*) FROM reservations WHERE equipment_id={devices[1]} AND booking_date='{tomorrow}' AND start_minute=840 AND status='confirmed'") == '1'
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(contender,student,870,900)
        b = pool.submit(contender,teacher,900,930)
        assert [a.result(timeout=15),b.result(timeout=15)] == [201,201]

    # Hold an uncommitted room reservation while the real HTTP booking waits.
    holder = subprocess.Popen(psql + ['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,text=True,bufsize=1)
    try:
        holder.stdin.write(f"BEGIN; INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute) VALUES ({lab},{student_id},'{tomorrow}',930,960); SELECT 'ROOM_READY';\n")
        holder.stdin.flush()
        while holder.stdout.readline().strip() != 'ROOM_READY':
            if holder.poll() is not None: raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(book,1,930,960)
            try:
                for _ in range(100):
                    if int(sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%book_equipment%'") or 0):
                        break
                    time.sleep(0.02)
                else:
                    raise AssertionError('HTTP booking did not wait on the room transaction')
            finally:
                holder.communicate('COMMIT;\n',timeout=10)
            assert future.result(timeout=15)[0] == 409
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.communicate(timeout=5)
    assert sql(f"SELECT count(*) FROM reservations WHERE equipment_id={devices[1]} AND booking_date='{tomorrow}' AND start_minute=930") == '0'
    slots = student.request(f'/api/resources/equipment/{devices[1]}?date={tomorrow}')[1]['slots']
    assert slots[28]['status']=='occupied' and slots[31]['status']=='occupied'
    print('PASS PB-05 parallel identical requests have one winner, adjacent requests both succeed, room transaction wait uses fresh committed occupancy, PB-04 updates')

    count = sql('SELECT count(*) FROM reservations')
    sql('ALTER TABLE laboratory_admissions RENAME TO laboratory_admissions_unavailable')
    try:
        assert book(start=960,end=990)[0] == 503
    finally:
        sql('ALTER TABLE laboratory_admissions_unavailable RENAME TO laboratory_admissions')
    assert sql('SELECT count(*) FROM reservations') == count
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={teacher_id}")
    try:
        assert book(start=960,end=990,client=teacher)[0] == 403
    finally:
        sql(f"UPDATE local_accounts SET role='teacher' WHERE id={teacher_id}")
    print('PASS PB-05 database failure leaves no reservation, current DB teacher role is rechecked')
