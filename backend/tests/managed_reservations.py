"""Scoped administrator schedules and live cancellation visibility."""
import json
import subprocess
from urllib.parse import urlencode


def check_managed_reservations(student, psql):
    def sql(statement):
        return subprocess.check_output(psql+['-qAtc',statement],text=True).strip()
    def login(account,password):
        client=type(student)();assert client.request('/local/login',dict(account=account,password=password))[0]==200;return client
    admin=login('admin-a','Admin-pass-42');other_admin=login('admin-b','Admin-pass-43')
    teacher=login('teacher-a','Teacher-päss-42');empty_admin=login('admin-none','Admin-pass-44')
    sid=student.request('/me')[1]['user']['id'];tid=teacher.request('/me')[1]['user']['id']
    aid=sql("SELECT id FROM local_accounts WHERE account='admin-a'");bid=sql("SELECT id FROM local_accounts WHERE account='admin-b'")
    day=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+1")
    next_day=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+2")
    sql("INSERT INTO laboratories(code,name) VALUES('SCHEDULE-A','预约安排甲'),('SCHEDULE-B','预约安排乙')")
    lab=sql("SELECT id FROM laboratories WHERE code='SCHEDULE-A'");other=sql("SELECT id FROM laboratories WHERE code='SCHEDULE-B'")
    sql(f"INSERT INTO administrator_labs VALUES({aid},{lab}),({bid},{other})")
    sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('SCHEDULE-E1','安排设备甲',{lab}),('SCHEDULE-E2','安排设备乙',{lab}),('SCHEDULE-E3','外室设备',{other})")
    devices={i:sql(f"SELECT id FROM equipment WHERE code='SCHEDULE-E{i}'") for i in (1,2,3)}
    def create(kind,start,owner_column='student_id',owner=sid,date=day,status='confirmed',source='NULL',reason='',target_lab=lab,device=devices[1]):
        column,target=('laboratory_id',target_lab) if kind=='laboratory' else ('equipment_id',device)
        return sql(f"INSERT INTO reservations({column},{owner_column},booking_date,start_minute,end_minute,status,cancellation_source,cancellation_reason,cancelled_at,purpose,participants) VALUES({target},{owner},'{date}',{start},{start+30},'{status}',{source},'{reason}',CASE WHEN '{status}'='cancelled' THEN '2026-11-01T02:30:00+00'::timestamptz END,'预约安排测试','[]') RETURNING id")
    own=create('equipment',540)
    room=create('laboratory',600,'local_account_id',tid)
    peer=create('equipment',660,device=devices[2])
    system=create('equipment',690,status='cancelled',source="'system'",reason='系统撤销准入')
    user=create('laboratory',720,status='cancelled',source="'user'",reason='本人调整实验')
    legacy=create('equipment',750,status='cancelled')
    later=create('equipment',540,date=next_day)
    foreign=create('equipment',540,device=devices[3])
    path=f'/api/admin/labs/{lab}/reservations'
    def listing(client=admin,**filters):
        status,body,headers=client.request(path+('?' + urlencode(filters) if filters else ''))
        assert status==200,body
        assert body['timezone']=='Asia/Shanghai' and headers['Cache-Control']=='no-store'
        return body['reservations']
    records={r['id']:r for r in listing()}
    assert set(records)=={own,room,peer,system,user,legacy,later}
    assert foreign not in records
    assert records[own]['owner']==dict(id=sid,role='student',name=student.request('/me')[1]['user']['name'],account=student.request('/me')[1]['user']['campus_id'])
    assert records[room]['owner']['role']=='teacher' and records[room]['owner']['account']=='teacher-a'
    assert records[room]['resource']['type']=='laboratory' and records[room]['purpose']=='预约安排测试'
    assert records[own]['start_time']=='09:00' and records[own]['end_time']=='09:30'
    assert {r['id'] for r in records.values() if r['can_cancel']} == {own,room,peer,later}
    assert records[system]['cancellation']==dict(source='system',reason='系统撤销准入',cancelled_at='2026-11-01 10:30:00')
    assert records[user]['cancellation']['source']=='user'
    assert records[legacy]['cancellation']['source'] is None
    assert all(r['cancellation'] is None for r in records.values() if r['status']=='confirmed')
    ordering=[(r['date'],r['start_minute'],int(r['id'])) for r in listing()]
    assert ordering==sorted(ordering,reverse=True)
    assert {r['id'] for r in listing(date=next_day)}=={later}
    assert {r['id'] for r in listing(status='cancelled')}=={system,user,legacy}
    assert {r['id'] for r in listing(equipment_id=devices[1],date=day,status='confirmed')}=={own,room}
    assert {r['id'] for r in listing(equipment_id=devices[2],date=day,status='confirmed')}=={peer,room}
    assert listing(equipment_id=devices[3])==[] and listing(equipment_id='999999')==[]
    assert listing(date='2032-02-29')==[]
    assert listing(role='administrator',lab_id=other,student_id='999')==listing()
    print('PASS PB-06 managed room/device schedules, owner identity, status/reasons, Shanghai timestamps, combined filters and room inclusion for device schedules')
    assert {r['id'] for r in listing(**{'from':day,'to':next_day},equipment_id=devices[1],status='confirmed')}=={own,room,later}
    assert {r['id'] for r in listing(**{'from':next_day})}=={later}
    assert {r['id'] for r in listing(to=day)}==set(records)-{later}
    assert listing(**{'from':day,'to':day},equipment_id=devices[3])==[]
    for filters in [{'from':'2030-02-29'},{'to':'today'},{'from':next_day,'to':day}]:
        assert admin.request(path+'?'+urlencode(filters))[0]==400
    assert other_admin.request(path+'?'+urlencode({'from':day,'to':next_day}))[0]==403
    print('PASS T-041 inclusive reservation date ranges, open bounds, device/status combinations, validation and scope')
    for client,expected in [(type(student)(),401),(student,403),(teacher,403),(other_admin,403),(empty_admin,403)]:
        assert client.request(path)[0]==expected
    assert admin.request(f'/api/admin/labs/{other}/reservations')[0]==403
    for filters in [dict(date='2030-02-29'),dict(date='today'),dict(equipment_id='-1'),dict(equipment_id='9'*19),dict(status='all'),dict(status='completed')]:
        assert admin.request(path+'?'+urlencode(filters))[0]==400
    assert admin.request('/api/admin/labs/invalid/reservations')[0]==400
    assert admin.request('/api/reservations/me')[0]==403
    assert admin.request('/api/reservations/'+own+'/cancel',{})[0]==403
    cancelled=student.request('/api/reservations/'+own+'/cancel',{'reason':'本人释放资源'})
    assert cancelled[0]==200
    assert {r['id']:r for r in listing()}[own]['cancellation']['reason']=='本人释放资源'
    student_records=student.request('/api/reservations/me')[1]
    assert any(n['reservation_id']==system for n in student_records['notifications'])
    assert own not in {n['reservation_id'] for n in student_records['notifications']}
    def revoke(reservation, client=admin, **fields):
        return client.request(f'{path}/{reservation}/cancel', dict(reason='  课程调整  ', **fields))

    assert revoke(room, type(student)())[0] == 401
    assert revoke(room, teacher)[0] == revoke(room, other_admin)[0] == 403
    assert revoke(foreign)[0] == 404
    assert admin.request(f'{path}/{room}/cancel', dict(reason='\n '))[0] == 400
    started = create('equipment', 540, date=sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date-1"))
    sql(f'INSERT INTO usage_records(reservation_id) VALUES({started})')
    assert revoke(started)[0] == 409
    assert revoke(room, actor={'id': bid})[0] == 200
    receipt = {r['id']: r for r in listing()}[room]['cancellation']
    assert receipt['reason'] == '课程调整' and receipt['source'] == 'administrator'
    assert receipt['actor']['id'] == aid and receipt['cancelled_at']
    assert admin.request(f'{path}/{room}/cancel', dict(reason='重试'))[0] == 200
    assert {r['id']: r for r in listing()}[room]['cancellation'] == receipt
    notices = [n for n in teacher.request('/api/reservations/me')[1]['notifications'] if n['reservation_id'] == room]
    assert len(notices) == 1 and notices[0]['source'] == 'administrator'
    assert notices[0]['cancelled_at'] == receipt['cancelled_at']
    assert room not in {n['reservation_id'] for n in student.request('/api/reservations/me')[1]['notifications']}
    assert create('equipment', 600)  # The room no longer occupies its devices.
    history = admin.request(f'/api/admin/labs/{lab}/history')[1]['events']
    assert any(e['reservation_id'] == room and e['action'] == 'cancelled' and e['actor']['id'] == aid for e in history)
    print('PASS T-029 scoped administrator cancellation with actor, one notification, released slots and live history')
    sql(f'DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}')
    assert admin.request(path)[0]==403 and admin.request(path+'?date=2032-02-29')[0]==403
    assert revoke(peer)[0] == 403
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    sql(f"UPDATE local_accounts SET role='teacher' WHERE id={aid}")
    try: assert admin.request(path)[0]==403
    finally: sql(f"UPDATE local_accounts SET role='administrator' WHERE id={aid}")
    sql('ALTER TABLE reservations RENAME TO managed_reservations_unavailable')
    try: assert admin.request(path)[0]==503
    finally: sql('ALTER TABLE managed_reservations_unavailable RENAME TO reservations')
    old_cookie='; '.join(f'{c.name}={c.value}' for c in admin.cookies)
    admin.request('/logout',{})
    assert type(student)().request(path,cookie=old_cookie)[0]==401
    print('PASS PB-06 live management scope and role revocation, no owner impersonation, refreshed cancellation visibility, empty results and DB errors')
