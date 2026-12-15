"""T-021 fault reports, impact confirmation, cancellation and ongoing usage."""

from concurrent.futures import ThreadPoolExecutor
import base64
import json
import subprocess
import time


def check_resource_faults(student, psql):
    def sql(query):
        return subprocess.check_output(psql+['-Atc',query],text=True).strip()

    admin, second, teacher, other, outsider = [type(student)() for _ in range(5)]
    for client, account, password in [(admin,'admin-a','Admin-pass-42'),(second,'admin-b','Admin-pass-43'),
                                      (teacher,'teacher-a','Teacher-päss-42'),(outsider,'admin-none','Admin-pass-44')]:
        assert client.request('/local/login',dict(account=account,password=password))[0]==200
    assert other.request('/student/login',dict(account='other',password='test-only'))[0]==200
    sid=student.request('/me')[1]['user']['id']
    tid=teacher.request('/me')[1]['user']['id']
    aid=admin.request('/me')[1]['user']['id']
    bid=second.request('/me')[1]['user']['id']
    oid=other.request('/me')[1]['user']['id']
    lab=sql("INSERT INTO laboratories(code,name) VALUES('FAULT-A','故障实验室') RETURNING id").splitlines()[0]
    other_lab=sql("INSERT INTO laboratories(code,name) VALUES('FAULT-B','另一实验室') RETURNING id").splitlines()[0]
    device=sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('FAULT-E1','故障设备',{lab}) RETURNING id").splitlines()[0]
    healthy=sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('FAULT-E2','正常设备',{lab}) RETURNING id").splitlines()[0]
    foreign=sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('FAULT-E3','其他设备',{other_lab}) RETURNING id").splitlines()[0]
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab}),({bid},{other_lab})')
    sql(f'INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES({lab},{sid}),({lab},{oid})')
    sql(f'INSERT INTO laboratory_openings SELECT {lab},(now() AT TIME ZONE \'Asia/Shanghai\')::date+d,0,1440 FROM generate_series(0,40)d')
    sql(f'INSERT INTO equipment_openings SELECT e.id,o.opening_date,0,1440 FROM equipment e JOIN laboratory_openings o ON o.laboratory_id=e.laboratory_id WHERE e.laboratory_id={lab}')
    sequence=0

    def booking(target=None, owner=None, days=None, usage=False, teacher_owner=False):
        nonlocal sequence
        sequence+=1
        target=target or device
        days=days if days is not None else sequence
        column='laboratory_id' if target==lab else 'equipment_id'
        owner_column='local_account_id' if teacher_owner else 'student_id'
        rid=sql(f"INSERT INTO reservations({column},{owner_column},booking_date,start_minute,end_minute) VALUES({target},{owner or (tid if teacher_owner else sid)},(now() AT TIME ZONE 'Asia/Shanghai')::date+({days}),0,1440) RETURNING id").splitlines()[0]
        if usage:
            sql(f"INSERT INTO usage_records(reservation_id,started_at) VALUES({rid},clock_timestamp()-interval '1 hour')")
        return rid

    def create(client=student, target=None, reservation=None, **extra):
        payload=dict(resource_type='laboratory' if target==lab else 'equipment',resource_id=target or device,description='运行时出现异常振动，请核实。')
        if reservation: payload['reservation_id']=reservation
        payload.update(extra)
        return client.request('/api/faults',payload)

    def fault(client=student, target=None, reservation=None):
        status,data,_=create(client,target,reservation)
        assert status==201,data
        return data['fault']['id']

    def detail(fid,client=admin):return client.request('/api/faults/'+fid)
    def managed(fid,action,body=None,client=admin,scope=None):
        return client.request(f'/api/admin/labs/{scope or lab}/faults/{fid}/{action}',body)
    def preview(fid,client=admin):
        status,data,_=managed(fid,'impact',client=client)
        assert status==200,data
        return data
    def decision(fid,kind='disable',client=admin,**changes):
        if kind=='disable':
            p=preview(fid,client)
            data=dict(revision=p['revision'],resource_status=p['resource_status'],
                      cancel_reservation_ids=p['impact']['cancel_reservation_ids'],retain_reservation_ids=p['impact']['retain_reservation_ids'])
        else:data=dict(revision=detail(fid,client)[1]['fault']['revision'])
        data.update(decision=kind,opinion='核实设备故障，停用并联系负责人。')
        data.update(changes)
        return managed(fid,'verify',data,client)

    current=booking(days=-1,usage=True)
    assert create(type(student)(),reservation=current)[0]==401
    assert create(other,reservation=current)[0]==404
    assert create(reservation=booking())[0]==409
    assert create(target=foreign,reservation=current)[0]==404
    assert create()[0]==404
    for body in [[],{},dict(resource_type='equipment',resource_id=int(device),description='x'),
                 dict(resource_type='wrong',resource_id=device,description='x'),
                 dict(resource_type='equipment',resource_id=device,description=' '),
                 dict(resource_type='equipment',resource_id=device,description='x',reservation_id=True)]:
        assert student.request('/api/faults',body)[0]==400,body
    fid=fault(reservation=current)
    original=detail(fid)[1]['fault']
    assert original['reporter']['id']==sid and original['reporter']['role']=='student'
    assert sql(f'SELECT status FROM equipment WHERE id={device}')=='active'
    assert detail(fid,other)[0]==404 and detail(fid,teacher)[0]==404
    assert detail(fid,second)[0]==403 and detail(fid,outsider)[0]==403
    assert admin.request('/api/faults/invalid')[0]==400
    assert admin.request(f'/api/admin/labs/{lab}/faults?status=bad')[0]==400
    assert managed(fid,'impact',client=student)[0]==403
    assert managed(fid,'impact',client=second)[0]==403
    assert managed(fid,'impact',scope=other_lab)[0]==404
    assert managed(fid,'verify',[])[0]==400
    for body in [{},dict(revision='0',decision='dismiss',opinion='无故障'),dict(revision=0,decision='x',opinion='无故障'),dict(revision=0,decision='dismiss',opinion=' '),dict(revision=0,decision='disable',opinion='确认')]:
        assert managed(fid,'verify',body)[0]==400,body
    assert any(f['id']==fid for f in student.request('/api/faults/me')[1]['faults'])
    assert all(f['reporter']['id']==oid for f in other.request('/api/faults/me')[1]['faults'])
    print('PASS T-021 report linkage, canonical identity, report-only availability, malformed input and private/scoped queries')

    png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGPQKb0HAAJQAYAdqL8jAAAAAElFTkSuQmCC')
    photo=dict(name='故障照片.png',content_type='image/png',data_base64=base64.b64encode(png).decode())
    stale=preview(fid)
    for body in [dict(photo,content_type='text/html'),dict(photo,data_base64='bad!'),dict(photo,data_base64=base64.b64encode(b'not-png').decode())]:
        assert student.request(f'/api/faults/{fid}/attachments',body)[0]==400
    assert other.request(f'/api/faults/{fid}/attachments',photo)[0]==404
    assert admin.request(f'/api/faults/{fid}/attachments',photo)[0]==403
    status,data,_=student.request(f'/api/faults/{fid}/attachments',photo)
    assert status==201,data
    attachment=data['fault']['attachments'][0]['id']
    response=student.opener.open('http://127.0.0.1:8080/api/fault-attachments/'+attachment)
    assert response.read()==png and response.headers['X-Content-Type-Options']=='nosniff'
    assert other.request('/api/fault-attachments/'+attachment)[0]==404
    assert second.request('/api/fault-attachments/'+attachment)[0]==404
    assert decision(fid,'dismiss',revision=stale['revision'])[0]==409
    status,data,_=decision(fid,'dismiss',opinion='核实为正常运转声音，不成立。')
    assert status==200 and data['fault']['status']=='dismissed'
    assert data['fault']['verification_opinion']=='核实为正常运转声音，不成立。'
    assert data['fault']['verified_by']['id']==aid and data['fault']['verified_at']
    assert data['fault']['impacts']==[]
    assert sql(f'SELECT status FROM equipment WHERE id={device}')=='active'
    assert managed(fid,'impact')[0]==409
    assert student.request(f'/api/faults/{fid}/attachments',photo)[0]==409
    print('PASS T-021 optional photo bytes/access, photo revision invalidation and dismissed reports retained without disabling')

    # The device failure cancels its device/whole-room bookings, preserving another device and all usage records.
    future_device=booking()
    future_room=booking(lab,owner=oid)
    unrelated=booking(healthy)
    past_unused=booking(days=-30)
    already_cancelled=booking()
    sql(f"UPDATE reservations SET status='cancelled',cancellation_source='user',cancellation_reason='本人取消',cancelled_at=clock_timestamp() WHERE id={already_cancelled}")
    before_usage=sql(f'SELECT to_jsonb(u) FROM usage_records u WHERE reservation_id={current}')
    fid=fault(reservation=current)
    p=preview(fid)
    assert future_device in p['impact']['cancel_reservation_ids'] and future_room in p['impact']['cancel_reservation_ids']
    assert current in p['impact']['retain_reservation_ids']
    assert all(r not in p['impact']['cancel_reservation_ids'] for r in [unrelated,past_unused,already_cancelled])
    added=booking()
    stale_payload=dict(revision=p['revision'],resource_status=p['resource_status'],decision='disable',opinion='确认',
                       cancel_reservation_ids=p['impact']['cancel_reservation_ids'],retain_reservation_ids=p['impact']['retain_reservation_ids'])
    assert managed(fid,'verify',stale_payload)[0]==409
    status,data,_=decision(fid)
    assert status==200,data
    saved=data['fault']
    assert saved['status']=='confirmed' and saved['verified_by']['id']==aid
    assert any(i['reservation_id']==current and i['effect']=='retained' for i in saved['impacts'])
    assert sql(f'SELECT status FROM equipment WHERE id={device}')=='disabled'
    assert sql(f'SELECT status FROM laboratories WHERE id={lab}')=='active'
    assert sql(f'SELECT status FROM equipment WHERE id={healthy}')=='active'
    released_day=sql(f'SELECT booking_date FROM reservations WHERE id={future_room}')
    slots=student.request(f'/api/resources/equipment/{healthy}?date={released_day}')[1]['slots']
    assert all(slot['status']=='free' for slot in slots)
    assert sql(f'SELECT status FROM reservations WHERE id={future_device}')=='cancelled'
    assert sql(f'SELECT status FROM reservations WHERE id={future_room}')=='cancelled'
    assert sql(f'SELECT status FROM reservations WHERE id={added}')=='cancelled'
    assert sql(f'SELECT status FROM reservations WHERE id={unrelated}')=='confirmed'
    assert sql(f'SELECT status FROM reservations WHERE id={past_unused}')=='confirmed'
    assert sql(f'SELECT cancellation_reason FROM reservations WHERE id={already_cancelled}')=='本人取消'
    assert sql(f'SELECT to_jsonb(u) FROM usage_records u WHERE reservation_id={current}')==before_usage
    assert any(i['fault_id']==fid and i['effect']=='retained'
               for i in student.request(f'/api/reservations/{current}/usage')[1]['usage']['fault_impacts'])
    personal=student.request('/api/reservations/me')[1]
    notification=next(n for n in personal['notifications'] if n['reservation_id']==future_device)
    assert notification['reason'].startswith('故障 #'+fid) and notification['cancelled_at']
    assert other.request('/api/reservations/'+future_room)[1]['reservation']['cancellation']['source']=='system'
    private=detail(fid,student)[1]['fault']
    assert not any(i['reservation_id']==future_room for i in private['impacts'])
    assert all('cancel_reservation_ids' not in h['details'] for h in private['history'])
    assert decision(fid,'dismiss')[0]==409
    assert managed(fid,'handling',dict(revision=saved['revision'],reservation_id=current,note='已联系负责人，停止操作并现场断电。'))[0]==200
    assert managed(fid,'handling',dict(revision=saved['revision'],reservation_id=current,note='过期提交'))[0]==409
    assert detail(fid)[1]['fault']['impacts']
    assert sql(f"SELECT handling_note FROM fault_reservation_impacts WHERE fault_id={fid} AND reservation_id={current}")=='已联系负责人，停止操作并现场断电。'
    new_day=sql("SELECT ((now() AT TIME ZONE 'Asia/Shanghai')::date+35)::text")
    assert student.request('/api/reservations/equipment',dict(equipment_id=device,date=new_day,start_minute=0,end_minute=30))[0]==409
    # Disabling the resource doesn't prevent its current owner from submitting an end check.
    end=dict(checklist_revision=0,ended_at=sql("SELECT to_char(clock_timestamp() AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')"),
             equipment_condition='已停止操作',environment_restoration='现场已隔离',anomalies='故障已上报',checks=[],attachment_ids=[])
    assert student.request(f'/api/reservations/{current}/handover',end)[0]==200
    print('PASS T-021 fresh impact confirmation, device/room linkage, atomic notifications, private impacts, ongoing usage handling and post-disable end checks')

    # Closing a laboratory cancels every device and room booking without toggling device statuses.
    whole_current=booking(lab,days=-2,usage=True)
    healthy_future=booking(healthy)
    room_future=booking(lab)
    close=fault(admin,target=lab)
    assert decision(close)[0]==200
    assert sql(f'SELECT status FROM reservations WHERE id={healthy_future}')=='cancelled'
    assert sql(f'SELECT status FROM reservations WHERE id={room_future}')=='cancelled'
    assert sql(f'SELECT status FROM reservations WHERE id={whole_current}')=='confirmed'
    assert sql(f'SELECT status FROM laboratories WHERE id={lab}')=='disabled'
    assert sql(f'SELECT status FROM equipment WHERE id={healthy}')=='active'
    assert sql(f'SELECT status FROM equipment WHERE id={device}')=='disabled'
    assert student.request('/api/reservations/equipment',dict(equipment_id=healthy,date=new_day,start_minute=0,end_minute=30))[0]==409
    print('PASS T-021 whole-laboratory closure, independent equipment status and preserved whole-room usage')

    # Two decisions against the same revision result in a single verification event.
    sql(f'INSERT INTO administrator_labs VALUES({bid},{lab})')
    concurrent=fault(admin,target=healthy)
    with ThreadPoolExecutor(2) as pool:
        pending=[pool.submit(decision,concurrent,'dismiss',c,revision=0) for c in [admin,second]]
        assert sorted(f.result(timeout=10)[0] for f in pending)==[200,409]
    assert len([e for e in detail(concurrent)[1]['fault']['history'] if e['action']=='dismiss'])==1

    # A failed history insert rolls back resource, reservations, notifications and impact records together.
    sql(f"UPDATE laboratories SET status='active' WHERE id={lab}; UPDATE equipment SET status='active' WHERE id={device}")
    candidate=fault(admin)
    victim=booking()
    snapshot=detail(candidate)[1]['fault']
    sql("CREATE FUNCTION reject_fault_event() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.action='disable' THEN RAISE EXCEPTION 'history unavailable'; END IF; RETURN NEW; END; $$; CREATE TRIGGER reject_fault_event BEFORE INSERT ON fault_events FOR EACH ROW EXECUTE FUNCTION reject_fault_event()")
    try:
        assert decision(candidate)[0]==503
        assert detail(candidate)[1]['fault']==snapshot
        assert sql(f'SELECT status FROM equipment WHERE id={device}')=='active'
        assert sql(f'SELECT status FROM reservations WHERE id={victim}')=='confirmed'
        assert sql(f'SELECT count(*) FROM fault_reservation_impacts WHERE fault_id={candidate}')=='0'
    finally:sql('DROP TRIGGER reject_fault_event ON fault_events; DROP FUNCTION reject_fault_event()')

    def verify_payload(fid):
        p = preview(fid)
        return dict(revision=p['revision'], resource_status=p['resource_status'], decision='disable',
                    opinion='核实故障', cancel_reservation_ids=p['impact']['cancel_reservation_ids'],
                    retain_reservation_ids=p['impact']['retain_reservation_ids'])

    def commit_while_waiting(write_sql, waiting_function, request):
        # Keep the first business operation uncommitted until the HTTP request waits on its lock.
        with ThreadPoolExecutor(1) as pool:
            holder = subprocess.Popen(psql + ['-qAt'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True)
            try:
                holder.stdin.write(f'BEGIN; {write_sql};\n')
                holder.stdin.flush()
                first = json.loads(holder.stdout.readline())
                pending = pool.submit(request)
                for _ in range(100):
                    if int(sql(f"SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%{waiting_function}%'")):
                        break
                    time.sleep(.02)
                else:
                    raise AssertionError(f'{waiting_function} did not wait for the first write')
                holder.communicate('COMMIT;\n', timeout=5)
                assert holder.returncode == 0
                return first, pending.result(timeout=10)
            finally:
                if holder.poll() is None:
                    holder.kill()
                    holder.communicate(timeout=5)

    booking_first = fault(admin)
    stale_payload = verify_payload(booking_first)
    booked, stale = commit_while_waiting(
        f"SELECT to_jsonb(b) FROM book_equipment({device},'student',{sid},'{new_day}',0,30) b",
        'manage_fault', lambda: managed(booking_first, 'verify', stale_payload))
    assert (booked['http_status'], stale[0]) == (201, 409), (booked, stale)
    new_id = str(booked['reservation_id'])
    assert detail(booking_first)[1]['fault']['status'] == 'reported'
    assert sql(f'SELECT status FROM reservations WHERE id={new_id}') == 'confirmed'
    assert new_id in preview(booking_first)['impact']['cancel_reservation_ids']
    assert decision(booking_first)[0] == 200
    booking_receipt = student.request(f'/api/reservations/{new_id}')[1]['reservation']
    assert booking_receipt['status'] == 'cancelled' and booking_receipt['cancellation']['source'] == 'system'
    assert any(n['reservation_id'] == new_id and n['cancelled_at']
               for n in student.request('/api/reservations/me')[1]['notifications'])
    print('PASS T-028 booking first: booking 201, stale disable 409, refreshed disable 200 and system notification')

    sql(f"UPDATE equipment SET status='active' WHERE id={device}")
    disable_first = fault(admin)
    disable_payload = json.dumps(verify_payload(disable_first), ensure_ascii=False)
    disabled, blocked = commit_while_waiting(
        f"SELECT manage_fault({disable_first},{lab},'administrator',{aid},'verify',$payload${disable_payload}$payload$::jsonb)",
        'book_equipment', lambda: student.request('/api/reservations/equipment',
            dict(equipment_id=device, date=new_day, start_minute=30, end_minute=60)))
    assert (disabled['http_status'], blocked[0]) == (200, 409), (disabled, blocked)
    assert sql(f"SELECT count(*) FROM reservations WHERE equipment_id={device} AND booking_date='{new_day}' AND start_minute=30") == '0'
    print('PASS T-028 disable first: disable 200, waiting booking 409 and no reservation written')

    # Arrival and disabling also serialize: a recorded usage survives; an unregistered reservation is cancelled.
    sql(f"UPDATE equipment SET status='active' WHERE id={device}")
    today_booking=booking(days=0)
    arrival_fault=fault(admin)
    p=preview(arrival_fault)
    payload=dict(revision=p['revision'],resource_status=p['resource_status'],decision='disable',opinion='停止使用并协调',
                 cancel_reservation_ids=p['impact']['cancel_reservation_ids'],retain_reservation_ids=p['impact']['retain_reservation_ids'])
    with ThreadPoolExecutor(2) as pool:
        disable=pool.submit(managed,arrival_fault,'verify',payload)
        arrival=pool.submit(student.request,f'/api/reservations/{today_booking}/usage',dict(confirmed=True,participants=[],operators=[dict(equipment_id=device,role='student',id=sid)]))
        disabled,started=disable.result(timeout=10),arrival.result(timeout=10)
    assert (disabled[0],started[0]) in [(200,409),(409,201)],(disabled,started)
    if started[0]==201:
        assert decision(arrival_fault)[0]==200
        assert sql(f'SELECT status FROM reservations WHERE id={today_booking}')=='confirmed'
        assert any(i['reservation_id']==today_booking and i['effect']=='retained' for i in detail(arrival_fault)[1]['fault']['impacts'])
    else:
        assert sql(f'SELECT status FROM reservations WHERE id={today_booking}')=='cancelled'
        assert sql(f'SELECT count(*) FROM usage_records WHERE reservation_id={today_booking}')=='0'
    teacher_booking=booking(healthy,days=-4,usage=True,teacher_owner=True)
    assert create(teacher,target=healthy,reservation=teacher_booking)[0]==201
    print('PASS T-021 arrival/disable concurrency, teacher reporting and rejected new bookings')

    # Revoking management while verification waits must take effect before the write.
    holder=subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        holder.stdin.write(f"BEGIN; SELECT id FROM laboratories WHERE id={lab} FOR UPDATE; DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}; SELECT 'READY';\n");holder.stdin.flush()
        while holder.stdout.readline().strip()!='READY':
            if holder.poll() is not None:raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            pending=pool.submit(managed,candidate,'verify',dict(revision=0,decision='dismiss',opinion='核实不成立'))
            for _ in range(100):
                if int(sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%manage_fault%'")):break
                time.sleep(.02)
            else:raise AssertionError('Verification did not wait for management revocation')
            holder.communicate('COMMIT;\n',timeout=5)
            assert pending.result(timeout=10)[0]==403
    finally:
        if holder.poll() is None:holder.kill();holder.communicate(timeout=5)
    assert all(f['id']!=candidate for f in admin.request('/api/faults/me')[1]['faults'])
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    print('PASS T-021 concurrent verification, transaction rollback and current authorization after lock waits')
