"""T-017 checklist configuration, photo persistence and end-submission transactions."""

import base64
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time
import urllib.error
from urllib.parse import urlencode


def check_usage_handover(student, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-Atc', statement], text=True).strip()

    admin, outsider, teacher, other = [type(student)() for _ in range(4)]
    assert admin.request('/local/login', {'account': 'admin-a', 'password': 'Admin-pass-42'})[0] == 200
    assert outsider.request('/local/login', {'account': 'admin-b', 'password': 'Admin-pass-43'})[0] == 200
    assert teacher.request('/local/login', {'account': 'teacher-a', 'password': 'Teacher-päss-42'})[0] == 200
    assert other.request('/student/login', {'account': 'other', 'password': 'test-only'})[0] == 200
    sid = student.request('/me')[1]['user']['id']
    tid = teacher.request('/me')[1]['user']['id']
    aid = sql("SELECT id FROM local_accounts WHERE account='admin-a'")
    lab = sql("INSERT INTO laboratories(code,name) VALUES('END-LAB','结束交接实验室') RETURNING id").splitlines()[0]
    device = sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('END-E','持续运行设备',{lab}) RETURNING id").splitlines()[0]
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    config_path = f'/api/admin/labs/{lab}/usage-checklist'
    items = [dict(id='running', label='持续运行设备保持规定状态', kind='boolean', required=True, photo_required=True),
             dict(id='keys', label='钥匙与物品交接', kind='text', required=True, photo_required=False),
             dict(id='optional', label='其他说明', kind='text', required=False, photo_required=False)]

    sequence = 0

    def booking(use=True, teacher_owner=False):
        nonlocal sequence
        sequence += 1
        owner = 'local_account_id' if teacher_owner else 'student_id'
        identity = tid if teacher_owner else sid
        reservation = sql(f"INSERT INTO reservations(equipment_id,{owner},booking_date,start_minute,end_minute) VALUES({device},{identity},(now() AT TIME ZONE 'Asia/Shanghai')::date-{sequence},0,30) RETURNING id").splitlines()[0]
        # Non-overlapping past bookings let us exercise actual overtime and legacy usage upgrades.
        if use:
            sql(f"INSERT INTO usage_records(reservation_id,started_at) VALUES({reservation},clock_timestamp()-interval '2 hours')")
        return reservation

    def path(r):
        return f'/api/reservations/{r}/handover'

    def payload(revision=1, photo=None):
        ids = [] if photo is None else [photo]
        return dict(checklist_revision=revision, ended_at=sql("SELECT to_char(clock_timestamp() AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')"),
                    equipment_condition='持续运行，读数正常', environment_restoration='台面已清理', anomalies='无',
                    item_handover='钥匙归还值班台', attachment_ids=ids,
                    checks=[dict(id='running', value=False, attachment_ids=ids), dict(id='keys', value='交还值班员')])

    assert type(student)().request(config_path)[0] == 401
    assert student.request(config_path)[0] == 403
    assert outsider.request(config_path)[0] == 403
    assert admin.request('/api/admin/labs/bad/usage-checklist')[0] == 400
    assert admin.request(config_path)[1]['checklist'] == dict(revision=0, items=[])
    for data in [{}, dict(revision=0,items={}), dict(revision=0,items=[items[0],items[0]]),
                 dict(revision=0,items=[dict(items[0],required='true')]),
                 dict(revision=0,items=[dict(items[0],kind='unknown')]),
                 dict(revision=0,items=[dict(items[0],label='  ')])]:
        assert admin.request(config_path,data)[0] == 400, data
    assert admin.request(config_path,dict(revision=0,items=items))[1]['checklist'] == dict(revision=1,items=items)
    assert admin.request(config_path,dict(revision=0,items=[]))[0] == 409
    sql(f'DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}')
    assert admin.request(config_path,dict(revision=1,items=[]))[0] == 403
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    print('PASS T-017 scoped live administrator authorization, checklist types, unique IDs and revision conflicts')

    r = booking()
    assert student.request(path(booking(False)))[0] == 409
    assert type(student)().request(path(r))[0] == 401
    assert other.request(path(r))[0] == 404
    assert teacher.request(path(r))[0] == 404
    assert outsider.request(path(r))[0] == 403
    assert admin.request(path(r))[0] == 200
    assert admin.request(path(r),payload())[0] == 403
    overview = student.request(path(r))[1]
    assert overview['usage']['status'] == 'in_progress' and overview['usage']['end_checks'] is None
    assert overview['attachments'] == [] and overview['checklist']['revision'] == 1
    photo_path = path(r) + '/attachments'
    png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII=')
    image = dict(name='恢复后.png',content_type='image/png',data_base64=base64.b64encode(png).decode())
    for bad in [{},dict(image,content_type='text/html'),dict(image,data_base64='%%%'),dict(image,data_base64=base64.b64encode(b'wrong').decode()),dict(image,name='')]:
        assert student.request(photo_path,bad)[0] == 400, bad
    assert other.request(photo_path,image)[0] == 404
    assert admin.request(photo_path,image)[0] == 403
    status, photo, _ = student.request(photo_path,image)
    assert status == 201, photo
    photo_id = photo['attachment']['id']
    assert photo['attachment']['size'] == len(png) and photo['attachment']['uploaded_by']['id'] == sid

    def download(client, identifier):
        try:
            response = client.opener.open('http://127.0.0.1:8080/api/usage-attachments/'+identifier,timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        return response.status,response.read(),response.headers

    status, raw, headers = download(student,photo_id)
    assert status == 200 and raw == png and headers['Content-Type'].startswith('image/png') and headers['Cache-Control'] == 'no-store'
    assert download(admin,photo_id)[0] == 200
    assert download(other,photo_id)[0] == 404 and download(outsider,photo_id)[0] == 404
    assert download(type(student)(),photo_id)[0] == 401
    # A normal multi-megabyte photo must cross Drogon's default in-memory body threshold.
    large = dict(image,data_base64=base64.b64encode(png+b'\0'*(2*1024*1024)).decode())
    assert student.request(photo_path,large)[0] == 201
    oversized = dict(image,data_base64=base64.b64encode(png+b'\0'*(5*1024*1024)).decode())
    assert student.request(photo_path,oversized)[0] == 400
    print('PASS T-017 persisted photo bytes, metadata, size/type validation and owner/manager-only download')

    valid = payload(photo=photo_id)
    invalid = [dict(valid,checklist_revision=0),dict(valid,ended_at='invalid'),dict(valid,ended_at='2026-02-30 12:00:00'),
               dict(valid,ended_at='2000-01-01 00:00:00'),dict(valid,ended_at='2999-01-01 00:00:00'),
               dict(valid,equipment_condition=' '),dict(valid,environment_restoration=None),dict(valid,anomalies=''),
               dict(valid,checks=[]),dict(valid,checks=valid['checks']+[valid['checks'][0]]),
               dict(valid,checks=[dict(id='unknown',value=True)]),dict(valid,checks=[dict(valid['checks'][0],value='true'),valid['checks'][1]]),
               dict(valid,attachment_ids=[]),dict(valid,attachment_ids=['999999999']),dict(valid,attachment_ids=[True]),
               dict(valid,checks=[dict(valid['checks'][0],attachment_ids=[]),valid['checks'][1]])]
    for i,data in enumerate(invalid):
        status,result,_ = student.request(path(r),data)
        assert status == (409 if i == 0 else 400),(i,status,result)
    assert student.request(path(r))[1]['usage']['status'] == 'in_progress'
    foreign = booking()
    foreign_photo = student.request(path(foreign)+'/attachments',image)[1]['attachment']['id']
    assert student.request(path(r),payload(photo=foreign_photo))[0] == 400
    # Disabled resources and revoked admissions must not prevent return of an existing use.
    sql(f"UPDATE equipment SET status='disabled' WHERE id={device}; UPDATE laboratories SET status='disabled' WHERE id={lab}")
    valid['checks'][0]['label'] = '伪造标题'
    valid['submitted_by'] = dict(id='999',role='administrator')
    status,receipt,_ = student.request(path(r),valid)
    assert status == 200,receipt
    saved = receipt['usage']
    assert saved['status'] == 'pending_acceptance' and saved['ended_at'] == valid['ended_at'] and saved['submitted_at']
    assert saved['submitted_by']['id'] == sid and saved['submitted_by']['role'] == 'student'
    assert saved['end_checks']['checks'][0]['label'] == items[0]['label']
    assert saved['end_checks']['checks'][0]['value'] is False
    assert saved['end_checks']['checks'][2]['value'] is None
    assert saved['end_checks']['attachment_ids'] == [photo_id]
    assert student.request(path(r),valid)[0] == 409
    assert student.request(photo_path,image)[0] == 409
    assert student.request('/api/reservations/'+r+'/usage')[1]['usage'] == saved
    assert student.request(path(r))[1]['usage'] == saved
    # Pending acceptance changes neither a reservation's schedule nor a resource's status.
    assert sql(f"SELECT status||':'||end_minute FROM reservations WHERE id={r}") == 'confirmed:30'
    assert sql(f'SELECT status FROM equipment WHERE id={device}') == 'disabled'
    assert admin.request(config_path,dict(revision=1,items=[]))[0] == 200
    assert student.request(path(r))[1]['usage'] == saved
    assert download(student,photo_id)[1] == png
    print('PASS T-017 required checks/photos, actual time and overtime, immutable snapshots, pending acceptance and duplicate protection')

    # Empty configurations still require the standard equipment/environment/anomaly fields.
    sql(f"UPDATE equipment SET status='active' WHERE id={device}; UPDATE laboratories SET status='active' WHERE id={lab}")
    empty = dict(payload(revision=2),checks=[])
    r2 = booking()
    second = type(student)()
    assert second.request('/student/login',{'account':'good','password':'test-only'})[0] == 200
    with ThreadPoolExecutor(2) as pool:
        responses = [pool.submit(c.request,path(r2),empty) for c in (student,second)]
        assert sorted(f.result(timeout=10)[0] for f in responses) == [200,409]
    tr = booking(teacher_owner=True)
    assert teacher.request(path(tr),empty)[0] == 200
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={tid}")
    try:
        assert teacher.request(path(tr))[0] == 404
    finally:
        sql(f"UPDATE local_accounts SET role='teacher' WHERE id={tid}")

    candidate = booking()
    holder = subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        data = json.dumps(dict(revision=2,items=items))
        holder.stdin.write(f"BEGIN; SELECT configure_usage_checklist({aid},{lab},true,'{data}'); SELECT 'READY';\n")
        holder.stdin.flush()
        while holder.stdout.readline().strip() != 'READY':
            if holder.poll() is not None: raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(student.request,path(candidate),empty)
            for _ in range(100):
                if int(sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%usage_handover%'") or 0): break
                time.sleep(.02)
            else: raise AssertionError('End submission did not wait for configuration')
            holder.communicate('COMMIT;\n',timeout=5)
            assert pending.result(timeout=10)[0] == 409
    finally:
        if holder.poll() is None: holder.kill(); holder.communicate(timeout=5)
    assert student.request(path(candidate))[1]['usage']['status'] == 'in_progress'
    # A DB exception during the update must roll back all submission fields.
    photo2 = student.request(path(candidate)+'/attachments',image)[1]['attachment']['id']
    sql("CREATE FUNCTION reject_end_submission() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'test update unavailable'; END; $$; CREATE TRIGGER reject_end BEFORE UPDATE ON usage_records FOR EACH ROW EXECUTE FUNCTION reject_end_submission()")
    try:
        assert student.request(path(candidate),payload(revision=3,photo=photo2))[0] == 503
    finally:
        sql('DROP TRIGGER reject_end ON usage_records; DROP FUNCTION reject_end_submission()')
    assert student.request(path(candidate))[1]['usage']['end_checks'] is None
    sql(f'DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}')
    assert admin.request(path(r))[0] == 403 and download(admin,photo_id)[0] == 404
    print('PASS T-017 teacher ownership, empty config, concurrent submit/config edits, live read authorization and atomic rollback')

    flow_lab = sql("INSERT INTO laboratories(code,name) VALUES('FOLLOW-LAB','交接总览实验室') RETURNING id").splitlines()[0]
    flow_device = sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('FOLLOW-E','交接设备',{flow_lab}) RETURNING id").splitlines()[0]
    idle_device = sql(f"INSERT INTO equipment(code,name,laboratory_id,status) VALUES('FOLLOW-IDLE','停用设备',{flow_lab},'disabled') RETURNING id").splitlines()[0]
    sql(f'INSERT INTO administrator_labs VALUES({aid},{flow_lab})')
    today = "(now() AT TIME ZONE 'Asia/Shanghai')::date"

    def new_booking(device, owner, value, day, start, end):
        return sql(f"""INSERT INTO reservations(equipment_id,{owner},booking_date,start_minute,end_minute)
            VALUES({device},{value},{day},{start},{end}) RETURNING id""").splitlines()[0]

    before = new_booking(flow_device,'student_id',sid,today,0,30)
    next_id = new_booking(flow_device,'local_account_id',tid,today+'+1',0,30)
    room = sql(f"""INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute)
        VALUES({flow_lab},{sid},{today}-1,0,30) RETURNING id""").splitlines()[0]
    sql(f"""INSERT INTO usage_records(reservation_id,started_at) VALUES({before},clock_timestamp()-interval '1 hour');
        INSERT INTO usage_records(reservation_id,started_at,operators)
        VALUES({room},clock_timestamp()-interval '2 days',jsonb_build_array(jsonb_build_object('equipment_id','{idle_device}')));
    """)
    checks_path = f'/api/admin/labs/{flow_lab}/equipment-checks'
    assert student.request(checks_path)[0] == 403 and outsider.request(checks_path)[0] == 403

    def checks():
        status,result,_ = admin.request(checks_path)
        assert status == 200,result
        by_device = {entry['id']:entry for entry in result['equipment']}
        assert by_device[idle_device]['status'] == 'disabled'
        assert by_device[idle_device]['checks'][0]['reservation_id'] == room
        return by_device[flow_device]['checks'][0]

    assert checks()['progress'] == 'in_use'
    # The recurring backend scan writes a persistent notification even without a list request.
    for _ in range(65):
        if sql(f'SELECT overtime_notified_at IS NOT NULL FROM usage_records WHERE reservation_id={room}') == 't':
            break
        time.sleep(.2)
    else:
        raise AssertionError('The background overtime check did not write a notification')
    def alerts(client):
        return [notice for notice in client.request('/api/reservations/me')[1]['overtime_notifications']
                if notice['reservation_id'] == room]
    first_alert = alerts(student)
    assert len(first_alert) == 1 and first_alert[0]['scheduled_end'].endswith('00:30:00')
    assert not first_alert[0]['usage_ended'] and alerts(teacher) == []
    sql('SELECT notify_overtime_usage()')
    assert alerts(student) == first_alert
    print('PASS T-038 background delivery, owner privacy and repeat scans preserve one notification')

    ended = sql("SELECT to_char(clock_timestamp() AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')")
    assert student.request(path(before)+'/end',dict(ended_at=ended))[0] == 200
    assert checks()['progress'] == 'unsubmitted'
    overview = student.request(path(before))[1]
    assert overview['next_reservation']['recipient']['id'] == tid
    handoff = dict(payload(revision=0),checks=[],ended_at=ended,
        next_reservation_id=next_id,next_starts_at=overview['next_reservation']['starts_at'])
    assert student.request(path(before),dict(handoff,next_reservation_id='99999'))[0] == 409
    status,detail,_ = student.request(path(before),handoff)
    assert status == 200 and detail['usage']['handover']['received_at'] is None,detail
    assert checks()['progress'] == 'waiting_for_handover'
    incoming_path = path(next_id)+'/incoming'
    assert other.request(incoming_path)[0] == 404
    assert student.request(incoming_path,dict(source_reservation_id=before))[0] == 404
    assert [entry['reservation_id'] for entry in teacher.request(incoming_path)[1]['incoming']] == [before]
    # A rescheduled target must be reconfirmed by the sender before the recipient can accept.
    sql(f'UPDATE reservations SET start_minute=30,end_minute=60 WHERE id={next_id}')
    assert teacher.request(incoming_path,dict(source_reservation_id=before))[0] == 409
    assert student.request(path(before)+'/refresh-transfer',{})[0] == 200
    assert teacher.request(incoming_path,dict(source_reservation_id=before))[0] == 200
    both = student.request(path(before))[1]['usage']
    assert both['status'] == 'pending_acceptance' and both['handover']['received_at']
    assert both['handover']['sender']['id'] == sid and both['handover']['recipient']['id'] == tid
    assert teacher.request(incoming_path,dict(source_reservation_id=before))[0] == 200
    assert student.request(path(before))[1]['usage'] == both
    print('PASS T-037 bilateral confirmation, stale successor refresh, recipient authorization and stable receipt')

    assert checks()['progress'] == 'submitted'
    assert admin.request(f'/api/admin/labs/{flow_lab}/handovers/{before}/review',dict(action='accept',revision=0,opinion='验收通过'))[0] == 200
    assert checks()['progress'] == 'accepted'
    solo = dict(payload(revision=0),ended_at=ended,checks=[])
    status, saved, _ = student.request(path(room),solo)
    assert status == 200 and saved['usage']['handover'] is None and saved['usage']['status'] == 'pending_acceptance',saved
    assert alerts(student)[0]['usage_ended']
    print('PASS T-039 scoped equipment states, room operators, unfinished and acceptance progress; T-037 solo end checks')

    first_day, last_day = sql(f"SELECT ({today}-1)::text || '|' || {today}::text").split('|')
    def filtered_checks(**filters):
        status, result, _ = admin.request(checks_path+'?'+urlencode(filters))
        assert status==200,result
        return {e['id']:[c['reservation_id'] for c in e['checks']] for e in result['equipment']}

    # The room's actual use started one day earlier than its booked date.
    assert filtered_checks(**{'from':first_day,'to':last_day}) == {idle_device:[room],flow_device:[before]}
    assert filtered_checks(**{'from':first_day,'to':first_day},equipment_id=idle_device) == {idle_device:[room]}
    assert filtered_checks(**{'from':last_day},equipment_id=idle_device) == {idle_device:[]}
    assert filtered_checks(to=first_day) == {idle_device:[room],flow_device:[]}
    assert admin.request(checks_path+'?equipment_id='+device)[0]==404
    for query in ['from=2030-02-29','to=today','from=2030-01-02&to=2030-01-01','equipment_id=-1']:
        assert admin.request(checks_path+'?'+query)[0]==400
    print('PASS T-041 equipment check date ranges use booking dates, include both endpoints, and combine with room-operator equipment scope')
