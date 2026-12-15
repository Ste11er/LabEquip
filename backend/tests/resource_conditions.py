"""Opening/permission management against real HTTP routes and PostgreSQL locks."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time


def check_conditions(student, psql):
    def sql(statement):
        return subprocess.check_output(psql+['-Atc',statement],text=True).strip()
    admin=type(student)(); admin.request('/local/login',{'account':'admin-a','password':'Admin-pass-42'})
    teacher=type(student)(); teacher.request('/local/login',{'account':'teacher-a','password':'Teacher-päss-42'})
    sid=student.request('/me')[1]['user']['id']; tid=teacher.request('/me')[1]['user']['id']
    aid=sql("SELECT id FROM local_accounts WHERE account='admin-a'")
    sql("INSERT INTO laboratories(code,name) VALUES ('COND-A','条件实验室甲'),('COND-B','条件实验室乙')")
    lab=sql("SELECT id FROM laboratories WHERE code='COND-A'"); other=sql("SELECT id FROM laboratories WHERE code='COND-B'")
    sql(f"INSERT INTO administrator_labs VALUES({aid},{lab})")
    sql(f"INSERT INTO equipment(code,name,laboratory_id,qualification_requirement) VALUES ('COND-E1','普通设备',{lab},''),('COND-E2','培训设备',{lab},'须培训'),('COND-E3','另一台培训设备',{lab},'须培训'),('COND-E4','外室设备',{other},'须培训')")
    devices={n:sql(f"SELECT id FROM equipment WHERE code='COND-E{n}'") for n in range(1,5)}
    tomorrow=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+11")
    path=f'/api/admin/labs/{lab}/conditions'
    def save(action,body,client=admin): return client.request(path+'/'+action,body)
    def read():
        status,body,_=admin.request(path); assert status==200,body; return body
    def openings(device='',windows=None,day=tomorrow):
        return save('opening',dict(equipment_id=device,date=day,windows=windows if windows is not None else [dict(start_minute=540,end_minute=1020)]))
    def permission(person_id=sid,role='student',kind='admission',device='',category='',grant=True,client=admin):
        return save('permission',dict(person={'role':role,'id':person_id},type=kind,equipment_id=device,category_id=category,grant=grant),client)
    def book(device=1,start=600,end=630,client=student): return client.request('/api/reservations/equipment',dict(equipment_id=devices[device],date=tomorrow,start_minute=start,end_minute=end))
    assert type(student)().request(path)[0]==401
    assert student.request(path)[0]==403 and teacher.request(path)[0]==403
    assert admin.request(f'/api/admin/labs/{other}/conditions')[0]==403
    assert 'password_hash' not in json.dumps(read()) and 'password_salt' not in json.dumps(read())
    assert openings(devices[1])[0]==409
    assert openings()[0]==200
    for n in (1,2,3): assert openings(devices[n])[0]==200
    for windows in [[dict(start_minute=541,end_minute=600)],[dict(start_minute=600,end_minute=540)],[dict(start_minute=-30,end_minute=600)],[dict(start_minute=540,end_minute=1470)],[dict(start_minute=540.5,end_minute=600)]]:
        assert openings(devices[1],windows)[0]==400
    assert openings(day='2026-02-30')[0]==400
    assert openings(devices[4])[0]==404
    assert openings(windows=[dict(start_minute=600,end_minute=1020)])[0]==409
    assert book()[0]==403
    assert permission(kind='qualification',device=devices[1])[0]==200
    assert book()[0]==403
    assert permission()[0]==200
    assert permission(person_id=tid,role='teacher')[0]==200
    status,body,_=book(); assert status==201,body; booking=body['reservation']['id']
    assert openings(devices[1],[])[0]==409
    assert save('requirement',{'access_requirement':'修改准入条件'})[0]==409
    assert len([o for o in read()['openings'] if o['resource_type']=='equipment' and o['resource_id']==devices[1]])==1
    assert book(2)[0]==403
    assert permission(kind='qualification',device=devices[2])[0]==200
    status,body,_=book(2,start=750,end=780); assert status==201,body; trained=body['reservation']['id']
    assert book(2,start=630,end=660,client=teacher)[0]==403
    assert permission(tid,'teacher','qualification',device=devices[2])[0]==200
    assert book(2,start=630,end=660,client=teacher)[0]==201
    response=permission(kind='qualification',device=devices[2],grant=False)
    assert response[0]==200 and trained in response[1]['cancelled_reservation_ids'],response
    mine=student.request('/api/reservations/me')[1]
    assert any(n['reservation_id']==trained and n['reason'] for n in mine['notifications'])
    assert sql(f'SELECT status FROM reservations WHERE id={booking}')=='confirmed'
    assert book(2,start=660,end=690)[0]==403
    print('PASS PB-03 half-hour openings, lab/device containment, invalid input, valid-booking protection, independent admission/qualification and student/teacher rules')
    assert save('category',{'equipment_id':devices[2],'code':'COND-CAT','name':'分析类'})[0]==409 # Teacher booking protects classification.
    sql(f"UPDATE reservations SET status='cancelled' WHERE equipment_id={devices[2]} AND status='confirmed'")
    assert save('category',{'equipment_id':devices[2],'code':'COND-CAT','name':'分析类'})[0]==200
    cat=sql("SELECT id FROM equipment_categories WHERE code='COND-CAT'")
    assert save('category',{'equipment_id':devices[3],'category_id':cat})[0]==200
    assert permission(kind='qualification',category=cat)[0]==200
    assert book(2,start=660,end=690)[0]==201
    status,body,_=book(3,start=690,end=720); assert status==201; third=body['reservation']['id']
    assert permission(kind='qualification',device=devices[3])[0]==200
    response=permission(kind='qualification',category=cat,grant=False); assert response[0]==200,response
    assert sql(f'SELECT status FROM reservations WHERE id={third}')=='confirmed' # A specific grant still qualifies.
    assert permission(kind='qualification',category=cat)[0]==200
    platform=type(student)()
    assert platform.request('/local/login',{'account':'platform-a','password':'Platform-pass-42'})[0]==200
    assert platform.request(f'/api/admin/labs/{other}/conditions/category',{'equipment_id':devices[4],'category_id':cat})[0]==200
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES({other},{sid}); INSERT INTO laboratory_openings VALUES({other},'{tomorrow}',540,1020); INSERT INTO equipment_openings VALUES({devices[4]},'{tomorrow}',540,1020)")
    assert [(s['laboratory_id'],s['device_count']) for s in read()['category_scopes'] if s['category_id']==cat]==[(lab,2)]
    assert permission(kind='qualification',category=cat)[0]==200
    assert book(4,start=720,end=750)[0]==403
    assert devices[4] not in {r['id'] for r in student.request(f'/api/resources?lab_id={other}')[1]['resources'] if r['type']=='equipment'}
    assert permission(kind='qualification',category=cat,client=platform)[0]==200
    status,body,_=book(4,start=720,end=750); assert status==201; foreign=body['reservation']['id']
    status,body,_=book(2,start=780,end=810); assert status==201; local=body['reservation']['id']
    response=permission(kind='qualification',category=cat,grant=False)
    assert response[0]==200 and response[1]['cancelled_reservation_ids']==[local],response
    assert sql(f'SELECT status FROM reservations WHERE id={foreign}')=='confirmed'
    assert sql(f'SELECT status FROM reservations WHERE id={third}')=='confirmed'
    sql(f"INSERT INTO administrator_labs VALUES({aid},{other})")
    # One grant now covers both managed laboratories, including coverage after repeated grants.
    for _ in range(2):
        assert permission(kind='qualification',category=cat)[0]==200
    assert {p['laboratory_id'] for p in read()['permissions'] if p['category_id']==cat and p['person_id']==sid}=={lab,other}
    assert sql(f"SELECT count(*) FROM equipment_qualifications WHERE category_id={cat} AND student_id={sid}")=='2'
    response=permission(kind='qualification',category=cat,grant=False); assert response[0]==200,response
    assert foreign in response[1]['cancelled_reservation_ids']
    print('PASS T-040 scoped category grants and revocations, partial and multi-lab coverage, student search and single-device fallback')
    # A participant losing admission invalidates a future room reservation, but not another owner's device booking.
    sql("INSERT INTO students(campus_id,name) VALUES ('conditions-participant','参与学生')")
    participant=sql("SELECT id FROM students WHERE campus_id='conditions-participant'")
    assert permission(participant)[0]==200
    sql(f"UPDATE reservations SET status='cancelled' WHERE equipment_id IN ({devices[1]},{devices[2]},{devices[3]}) AND status='confirmed'")
    room=sql(f'''INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute,participants) VALUES ({lab},{sid},'{tomorrow}',840,870,'[{{"role":"student","id":"{participant}"}}]') RETURNING id''').splitlines()[0]
    response=permission(participant,grant=False); assert response[0]==200 and room in response[1]['cancelled_reservation_ids']
    status,body,_=book(start=900,end=930); assert status==201; used=body['reservation']['id']
    sql(f'INSERT INTO usage_records(reservation_id) VALUES({used})')
    begun=sql(f"INSERT INTO reservations(equipment_id,student_id,booking_date,start_minute,end_minute) VALUES({devices[1]},{sid},(now() AT TIME ZONE 'Asia/Shanghai')::date-1,540,570) RETURNING id").splitlines()[0]
    response=permission(grant=False); assert response[0]==200,response
    assert sql(f"SELECT count(*) FROM reservations WHERE id IN ({used},{begun}) AND status='confirmed'")=='2'
    assert book(start=930,end=960)[0]==403
    assert save('permission',{'person':{'role':'teacher','id':sid},'type':'admission'})[0]==400
    assert save('permission',{'person':{'role':'administrator','id':aid},'type':'admission','grant':True})[0]==400
    print('PASS PB-03 participant revocation, full-room release, retained begun/registered use and denial of new bookings')
    # A waiting booking must observe revocation committed while holding the lab lock.
    assert permission()[0]==200
    holder=subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    payload=json.dumps({'person':{'role':'student','id':sid},'type':'admission','grant':False})
    holder.stdin.write(f"BEGIN; SELECT resource_conditions({aid},{lab},'permission','{payload}'::jsonb); SELECT 'LOCKED';\n"); holder.stdin.flush()
    while holder.stdout.readline().strip()!='LOCKED':
        if holder.poll() is not None: raise RuntimeError('Revocation transaction failed')
    with ThreadPoolExecutor() as pool:
        pending=pool.submit(book,1,960,990)
        time.sleep(.15); assert not pending.done()
        holder.stdin.write('COMMIT;\n');holder.stdin.close()
        assert pending.result()[0]==403
    holder.wait(timeout=5)
    print('PASS PB-03 booking waits for revocation and reads current committed authorization')

    # Keep both sides of a partial removal, and reject stale previews or removal over a booking.
    def interval(start, end):
        return {'start_minute':start, 'end_minute':end}
    before=read()['openings']
    cut=dict(date=tomorrow,windows=[interval(540,660),interval(720,1020)])
    status,preview,_=save('opening',dict(cut,preview=True))
    assert status==200,preview
    confirmation=preview['confirmation']
    assert confirmation['removed']==[interval(660,720)]
    assert len(confirmation['impacts'])==3 and read()['openings']==before
    assert confirmation['impacts'][0]['remaining']==cut['windows']
    assert save('opening',cut)[0]==409
    assert openings(devices[2],[interval(540,690)])[0]==200
    adjusted=read()['openings']
    assert save('opening',dict(cut,confirmation=confirmation))[0]==409
    assert read()['openings']==adjusted
    confirmation=save('opening',dict(cut,preview=True))[1]['confirmation']
    assert save('opening',dict(cut,confirmation=confirmation))[0]==200
    after=read()['openings']
    assert [(o['start_minute'],o['end_minute']) for o in after
            if o['resource_id']==devices[1] and o['resource_type']=='equipment']==[(540,660),(720,1020)]
    blocked=dict(date=tomorrow,windows=[])
    confirmation=save('opening',dict(blocked,preview=True))[1]['confirmation']
    status,body,_=save('opening',dict(blocked,confirmation=confirmation))
    assert status==409 and '有效预约' in body['message'] and read()['openings']==after
    # On a different date a complete removal clears the room and its devices only.
    day=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+14")
    assert openings(day=day)[0]==200 and openings(devices[1],day=day)[0]==200
    clear=dict(date=day,windows=[])
    confirmation=save('opening',dict(clear,preview=True))[1]['confirmation']
    assert len(confirmation['impacts'])==1 and confirmation['impacts'][0]['remaining']==[]
    assert save('opening',dict(clear,confirmation=confirmation))[0]==200
    assert read()['openings']==after
    print('PASS T-032 confirmation, partial and complete linked removal, stale preview and effective reservation rollback')
