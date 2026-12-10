"""Whole-room reservations, participant identity and room/device mutual exclusion."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import threading
import time


def check_laboratory_reservations(student, psql):
    def sql(statement):
        return subprocess.check_output(psql+['-Atc',statement],text=True).strip()
    day=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+12")
    yesterday=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date-1")
    sid=student.request('/me')[1]['user']['id']; campus=student.request('/me')[1]['user']['campus_id']
    teacher=type(student)(); teacher.request('/local/login',{'account':'teacher-a','password':'Teacher-päss-42'})
    tid=teacher.request('/me')[1]['user']['id']
    admin=type(student)(); admin.request('/local/login',{'account':'admin-none','password':'Admin-pass-44'})
    sql("INSERT INTO laboratories(code,name) VALUES('ROOM-A','整室预约实验室'),('ROOM-B','其他实验室')")
    lab=sql("SELECT id FROM laboratories WHERE code='ROOM-A'"); other=sql("SELECT id FROM laboratories WHERE code='ROOM-B'")
    sql(f"INSERT INTO equipment(code,name,laboratory_id,qualification_requirement) VALUES('ROOM-E1','普通设备',{lab},''),('ROOM-E2','培训设备',{lab},'须培训')")
    device=sql("SELECT id FROM equipment WHERE code='ROOM-E1'")
    sql(f"INSERT INTO laboratory_openings VALUES({lab},'{day}',540,720),({lab},'{day}',780,1440),({other},'{day}',540,1440)")
    sql(f"INSERT INTO equipment_openings SELECT id,'{day}',540,1440 FROM equipment WHERE laboratory_id={lab}")
    def room(client=student,start=540,end=570,**extra):
        body=dict(laboratory_id=lab,date=day,start_minute=start,end_minute=end,purpose='基础物理实验',participants=[])
        body.update(extra); return client.request('/api/reservations/laboratory',body)
    def book_device(client=student,start=540,end=570):
        return client.request('/api/reservations/equipment',dict(equipment_id=device,date=day,start_minute=start,end_minute=end))
    assert room(type(student)())[0]==401
    assert room(admin)[0]==403
    assert room()[0]==403
    # Qualification never substitutes for room admission.
    sql(f"INSERT INTO equipment_qualifications(equipment_id,student_id) VALUES({device},{sid})")
    assert room()[0]==403
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES({lab},{sid})")
    assert room(teacher)[0]==403
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,local_account_id) VALUES({lab},{tid})")
    sql("INSERT INTO students(campus_id,name) VALUES('room-participant','参与学生')")
    participant_id=sql("SELECT id FROM students WHERE campus_id='room-participant'")
    assert room(participants=[dict(role='student',account='room-participant')])[0]==403
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES({lab},{participant_id})")
    for extra in [dict(purpose=' '),dict(participants=None),dict(participants={}),dict(participants=[{'role':'administrator','account':'admin-a'}]),dict(participants=[{'role':'student','account':123}]),dict(participants=[{}]),dict(participants=['room-participant']),dict(date=yesterday),dict(date='2030-02-29'),dict(start_minute=True),dict(start_minute=541),dict(start_minute=570,end_minute=540),dict(end_minute=1470)]:
        assert room(**extra)[0]==400,extra
    assert room(laboratory_id='999999')[0]==404
    assert room(laboratory_id=other)[0]==403
    assert room(start=690,end=810)[0]==409
    assert room(participants=[dict(role='teacher',account='admin-a')])[0]==403
    assert room(participants=[dict(role='student',account='unknown')])[0]==403
    sql(f"UPDATE laboratories SET status='disabled' WHERE id={lab}")
    assert room()[0]==409
    sql(f"UPDATE laboratories SET status='active' WHERE id={lab}; UPDATE equipment SET status='disabled' WHERE code='ROOM-E2'")
    assert room()[0]==409
    assert book_device()[0]==201 # A stopped peer device does not stop this device.
    sql(f"UPDATE reservations SET status='cancelled' WHERE equipment_id={device}; UPDATE equipment SET status='active' WHERE code='ROOM-E2'")
    people=[dict(role='student',account='room-participant',id=tid,name='伪造姓名'),dict(role='student',account='room-participant')]
    status,body,headers=room(purpose='  集体实验  ',participants=people,student_id='999',role='administrator')
    assert status==201,body
    receipt=body['reservation']; rid=receipt['id']
    assert headers['Cache-Control']=='no-store' and receipt['purpose']=='集体实验'
    assert receipt['participants']==[dict(role='student',account='room-participant',id=participant_id,name='参与学生')]
    assert sql(f'SELECT student_id FROM reservations WHERE id={rid}')==sid
    detail=student.request('/api/reservations/'+rid)[1]['reservation']
    assert detail['purpose']==receipt['purpose'] and detail['participants']==receipt['participants']
    assert teacher.request('/api/reservations/'+rid)[0]==404
    assert room()[0]==409 and book_device()[0]==409
    assert room(teacher,start=570,end=600,participants=[dict(role='student',account=campus)])[0]==201
    assert room(start=600,end=630,participants=[dict(role='student',account=campus)])[1]['reservation']['participants']==[]
    print('PASS PB-05 room identity/admission, participant validation/canonical snapshots, purpose, operating conditions, privacy and adjacent slots')
    assert book_device(start=630,end=660)[0]==201
    assert room(start=630,end=660)[0]==409
    assert student.request('/api/reservations/'+rid+'/cancel',{})[0]==200
    assert book_device()[0]==201
    barrier=threading.Barrier(2)
    def contend(kind,client,start):
        barrier.wait(timeout=5)
        return (room(client,start,start+30) if kind=='room' else book_device(client,start,start+30))[0]
    with ThreadPoolExecutor(2) as pool:
        a=pool.submit(contend,'room',student,780);b=pool.submit(contend,'room',teacher,780)
        assert sorted([a.result(timeout=15),b.result(timeout=15)])==[201,409]
    with ThreadPoolExecutor(2) as pool:
        a=pool.submit(contend,'room',student,810);b=pool.submit(contend,'device',teacher,810)
        assert sorted([a.result(timeout=15),b.result(timeout=15)])==[201,409]
    assert room(start=1410,end=1440)[0]==201
    slots=student.request(f'/api/resources/equipment/{device}?date={day}')[1]['slots']
    assert slots[47]['status']=='occupied'
    print('PASS PB-05 room/device bidirectional conflicts, cancellation release, room-room and room-device concurrency, midnight boundary')
    # A room waiting for a device transaction must see its committed occupancy.
    holder=subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
    try:
        holder.stdin.write(f"BEGIN; INSERT INTO reservations(equipment_id,student_id,booking_date,start_minute,end_minute) VALUES({device},{sid},'{day}',870,900); SELECT 'READY';\n");holder.stdin.flush()
        while holder.stdout.readline().strip()!='READY':
            if holder.poll() is not None: raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            pending=pool.submit(room,teacher,870,900)
            for _ in range(100):
                if int(sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%book_laboratory%'") or 0): break
                time.sleep(.02)
            else: raise AssertionError('Room request did not wait')
            holder.communicate('COMMIT;\n',timeout=10)
            assert pending.result(timeout=15)[0]==409
    finally:
        if holder.poll() is None: holder.kill();holder.communicate(timeout=5)
    # Existing PB-03 revocation also recognizes canonical participant snapshots.
    admin_a=sql("SELECT id FROM local_accounts WHERE account='admin-a'")
    sql(f"INSERT INTO administrator_labs VALUES({admin_a},{lab})")
    manager=type(student)(); manager.request('/local/login',{'account':'admin-a','password':'Admin-pass-42'})
    status,body,_=room(start=930,end=960,participants=[dict(role='student',account='room-participant')]);assert status==201
    affected=body['reservation']['id']
    response=manager.request(f'/api/admin/labs/{lab}/conditions/permission',dict(person={'role':'student','id':participant_id},type='admission',grant=False))
    assert response[0]==200 and affected in response[1]['cancelled_reservation_ids'],response
    assert any(n['reservation_id']==affected for n in student.request('/api/reservations/me')[1]['notifications'])
    assert room(start=930,end=960,participants=[dict(role='student',account='room-participant')])[0]==403
    count=sql('SELECT count(*) FROM reservations')
    sql('ALTER TABLE laboratory_admissions RENAME TO room_admissions_unavailable')
    try: assert room(start=990,end=1020)[0]==503
    finally: sql('ALTER TABLE room_admissions_unavailable RENAME TO laboratory_admissions')
    assert sql('SELECT count(*) FROM reservations')==count
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={tid}")
    try: assert room(teacher,start=990,end=1020)[0]==403
    finally: sql(f"UPDATE local_accounts SET role='teacher' WHERE id={tid}")
    print('PASS PB-05 fresh occupancy after lock wait, participant revocation notifications, failed writes and current teacher role')

    sql("INSERT INTO students(campus_id,name) SELECT 'class-'||n,'班级学生'||n FROM generate_series(1,60) n")
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) SELECT {lab},id FROM students WHERE campus_id LIKE 'class-%'")
    roster_url = f'/api/reservations/laboratory/{lab}/participants/preview'
    accounts = [f'class-{n}' for n in range(1,61)] + [' class-1 ', 'room-participant', 'unknown', campus]
    assert type(student)().request(roster_url, dict(accounts=accounts))[0] == 401
    assert admin.request(roster_url, dict(accounts=accounts))[0] == 403
    assert student.request(f'/api/reservations/laboratory/{other}/participants/preview', dict(accounts=accounts))[0] == 403
    assert student.request(roster_url, dict(accounts=['\n']))[0] == 400
    status, result, _ = student.request(roster_url, dict(accounts=accounts))
    assert status == 200, result
    assert len(result['students']) == 63
    indexed = {row['account']:row for row in result['students']}
    assert indexed['class-1']['duplicates'] == 1 and indexed['class-1']['name'] == '班级学生1'
    assert indexed['room-participant']['status'] == 'not_admitted' and indexed['room-participant']['name'] is None
    assert indexed['unknown']['status'] == 'unmatched' and indexed[campus]['status'] == 'owner'
    eligible = [dict(role='student', account=row['account']) for row in result['students'] if row['status']=='admitted']
    assert len(eligible) == 60
    sql(f"DELETE FROM laboratory_admissions WHERE laboratory_id={lab} AND student_id=(SELECT id FROM students WHERE campus_id='class-1')")
    assert room(start=990,end=1020,participants=eligible)[0] == 403
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) SELECT {lab},id FROM students WHERE campus_id='class-1'")
    status, receipt, _ = room(start=990,end=1020,participants=eligible)
    assert status == 201 and len(receipt['reservation']['participants']) == 60, receipt
    print('PASS T-030 whole-class participant preview, duplicate and missing admission states, live revalidation and 60-person booking')

    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES ({other},{sid})")
    other_device=sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('ROOM-E3','外室设备',{other}) RETURNING id").splitlines()[0]
    sql(f"INSERT INTO equipment_openings VALUES ({other_device},'{day}',540,1440)")
    def book_other(start,end):
        return student.request('/api/reservations/equipment',dict(
            equipment_id=other_device,date=day,start_minute=start,end_minute=end))
    status,body,_=book_other(1050,1080)
    assert status==201,body
    device_booking=body['reservation']['id']
    assert room(start=1020,end=1110)[0]==409
    assert book_other(990,1020)[0]==409
    room_slots=f'/api/resources/laboratory/{lab}?date={day}'
    slots=student.request(room_slots)[1]['slots']
    assert slots[34]['selectable'] and not slots[35]['selectable'] and slots[36]['selectable']
    assert '已有的预约' in slots[35]['reason']

    room_booking=receipt['reservation']['id']
    def adjust(booking,start,end,client=student,date=day):
        return client.request(f'/api/reservations/{booking}/reschedule',dict(
            date=date,start_minute=start,end_minute=end))
    def detail(booking):
        return student.request(f'/api/reservations/{booking}')[1]['reservation']
    before=detail(room_booking)
    assert adjust(room_booking,1020,1110)[0]==409
    assert adjust(room_booking,690,810)[0]==409
    assert adjust(room_booking,1020,1050,teacher)[0]==404
    assert adjust(room_booking,1020,1050,admin)[0]==403
    assert adjust(room_booking,1020,1050,type(student)())[0]==401
    assert adjust(room_booking,1021,1050)[0]==400
    assert detail(room_booking)==before
    assert student.request(room_slots+f'&reschedule_id={room_booking}')[1]['slots'][33]['selectable']
    assert not teacher.request(room_slots+f'&reschedule_id={room_booking}')[1]['slots'][33]['selectable']
    assert adjust(room_booking,1020,1050)[0]==200
    after=detail(room_booking)
    assert after['id']==before['id'] and after['start_minute']==1020
    assert (after['resource'],after['purpose'],after['participants'])==(before['resource'],before['purpose'],before['participants'])
    assert book_other(990,1020)[0]==201
    assert adjust(device_booking,1020,1080)[0]==409 and detail(device_booking)['start_minute']==1050
    assert adjust(device_booking,1080,1110)[0]==200
    assert detail(device_booking)['start_minute']==1080
    assert room(start=1050,end=1080)[0]==201
    sql(f"INSERT INTO usage_records(reservation_id) VALUES ({device_booking})")
    assert adjust(device_booking,1110,1140)[0]==409
    assert detail(device_booking)['start_minute']==1080
    assert adjust(rid,1110,1140)[0]==409
    print('PASS T-033 requester-only availability, blocked cross-resource ranges, room/device rescheduling and original bookings retained on rejection')

    def cross_lab(client_call):
        barrier.wait(timeout=5)
        return client_call()[0]
    with ThreadPoolExecutor(2) as pool:
        a=pool.submit(cross_lab,lambda:room(start=1140,end=1170))
        b=pool.submit(cross_lab,lambda:book_other(1140,1170))
        assert sorted([a.result(timeout=15),b.result(timeout=15)])==[201,409]
    print('PASS T-033 concurrent requests by one owner in different laboratories have one winner')
