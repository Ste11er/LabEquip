"""T-019 acceptance, assignment, result and repeated recheck against real HTTP/SQL."""

from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time


def check_usage_acceptance(student, psql):
    def sql(statement):
        return subprocess.check_output(psql+['-Atc',statement],text=True).strip()

    admin, second, outsider, teacher, other = [type(student)() for _ in range(5)]
    for client, account, password in [(admin,'admin-a','Admin-pass-42'),(second,'admin-b','Admin-pass-43'),(outsider,'admin-none','Admin-pass-44'),(teacher,'teacher-a','Teacher-päss-42')]:
        assert client.request('/local/login',dict(account=account,password=password))[0] == 200
    assert other.request('/student/login',dict(account='other',password='test-only'))[0] == 200
    sid = student.request('/me')[1]['user']['id']
    tid = teacher.request('/me')[1]['user']['id']
    aid = admin.request('/me')[1]['user']['id']
    bid = second.request('/me')[1]['user']['id']
    oid = other.request('/me')[1]['user']['id']
    owner = dict(role='student',id=sid)
    operator = dict(role='teacher',id=tid)
    lab = sql("INSERT INTO laboratories(code,name) VALUES('REVIEW-LAB','验收实验室') RETURNING id").splitlines()[0]
    device = sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('REVIEW-E','验收设备',{lab}) RETURNING id").splitlines()[0]
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab}),({bid},{lab})')
    sequence = 0

    def booking(kind='equipment', teacher_owner=False, stage='pending'):
        nonlocal sequence
        sequence += 1
        column = 'local_account_id' if teacher_owner else 'student_id'
        target = 'equipment_id' if kind == 'equipment' else 'laboratory_id'
        rid = sql(f"INSERT INTO reservations({target},{column},booking_date,start_minute,end_minute) VALUES({device if kind=='equipment' else lab},{tid if teacher_owner else sid},(now() AT TIME ZONE 'Asia/Shanghai')::date-{sequence},0,30) RETURNING id").splitlines()[0]
        if stage == 'missing': return rid
        sql(f"INSERT INTO usage_records(reservation_id,started_at) VALUES({rid},clock_timestamp()-interval '2 hours')")
        if stage == 'pending':
            body = dict(checklist_revision=0,ended_at=sql("SELECT to_char(clock_timestamp() AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')"),equipment_condition='正常',environment_restoration='已清理',anomalies='无',checks=[],attachment_ids=[])
            assert (teacher if teacher_owner else student).request(f'/api/reservations/{rid}/handover',body)[0] == 200
        return rid

    def detail(r,client=admin):return client.request(f'/api/reservations/{r}/acceptance')
    def review(r,body,client=admin,lab_id=lab):return client.request(f'/api/admin/labs/{lab_id}/handovers/{r}/review',body)
    def action(r,op='accept',revision=0,**more):
        payload=dict(action=op,revision=revision,opinion='已核对归还情况')
        payload.update(more)
        return payload
    def result(issue,revision,text='已完成整改',client=student):return client.request(f'/api/rectifications/{issue}/result',dict(revision=revision,result=text))
    def queue(client=admin,suffix=''):return client.request(f'/api/admin/labs/{lab}/handovers'+suffix)

    r = booking()
    before = student.request(f'/api/reservations/{r}/handover')[1]['usage']
    assert type(student)().request(f'/api/reservations/{r}/acceptance')[0] == 401
    assert queue(type(student)())[0] == 401
    assert queue(student)[0] == 403 and queue(outsider)[0] == 403
    assert detail(r,other)[0] == 404 and detail(r,teacher)[0] == 404 and detail(r,outsider)[0] == 403
    assert student.request('/api/reservations/bad/acceptance')[0] == 400
    assert detail('999999999')[0] == 404
    assert detail(booking(stage='missing'))[0] == 409
    assert review(booking(stage='started'),action(r))[0] == 409
    assert review(r,action(r),student)[0] == 403
    assert review(r,action(r),lab_id='999999999')[0] == 404
    for body in [[],{},dict(action='invalid'),dict(action='accept',revision='0',opinion='ok'),dict(action='accept',revision=0,opinion=' '),dict(action='accept',revision=0,opinion=True)]:
        assert review(r,body)[0] == 400,body
    assert queue(suffix='?status=invalid')[0] == 400
    status,payload,headers=queue(suffix='?status=pending_acceptance')
    assert status == 200 and headers['Cache-Control']=='no-store'
    assert payload['handovers'] and all(item['usage']['status']=='pending_acceptance' for item in payload['handovers'])
    assert {p['role'] for p in payload['assignee_options']} == {'student','teacher','administrator'}
    assert detail(r,student)[1]['can_review'] is False and detail(r)[1]['can_review'] is True
    status,receipt,headers=review(r,dict(action(r),actor={'id':'999'},completed_at='2000-01-01'))
    assert status==200,receipt
    saved=receipt['review']['usage']
    assert saved['status']=='completed' and saved['completed_by']['id']==aid and saved['completed_at']
    assert saved['review_revision']==1 and saved['end_checks']==before['end_checks']
    event=receipt['review']['history'][0]
    assert event['action']=='accept' and event['actor']['id']==aid and event['recorded_at']
    assert review(r,action(r,revision=1))[0]==409
    assert detail(r,student)[1]['review']==receipt['review']
    assert sql(f'SELECT status FROM equipment WHERE id={device}')=='active'
    assert any(item['usage']['reservation_id']==r for item in queue(suffix='?status=completed')[1]['handovers'])
    print('PASS T-019 live authorization, private reads, submitted-only queue, canonical actor/time, normal acceptance and unchanged checks/resources')

    r=booking('laboratory')
    issues=[dict(description='台面仍有残留物',assignee=dict(owner,name='伪造姓名')),dict(description='设备线缆需整理',assignee=operator)]
    for issue_list in [[],[dict(description='',assignee=owner)],[dict(description='检查',assignee=dict(role='student',id=1))],[dict(description='检查',assignee=dict(role='administrator',id=outsider.request('/me')[1]['user']['id']))], [issues[0],dict(description='无效人员',assignee=dict(role='student',id='999999999'))]]:
        assert review(r,action(r,'rectify',issues=issue_list))[0]==400,issue_list
        assert detail(r)[1]['review']['rectifications']==[]
    status,receipt,_=review(r,action(r,'rectify',issues=issues))
    assert status==200,receipt
    first,other_issue=receipt['review']['rectifications']
    i,j=first['id'],other_issue['id']
    assert first['assignee']['name']!='伪造姓名' and first['status']=='assigned'
    assert receipt['review']['usage']['status']=='rectification'
    assert review(r,action(r,revision=1))[0]==409
    assert review(r,action(r,'recheck',revision=1,rectification_id=i,decision='pass'))[0]==409
    assert result(i,1,client=other)[0]==404 and result(i,1,client=admin)[0]==404
    assert result(i,1,text=' ')[0]==400
    assert result(i,0)[0]==409
    assert result(i,1)[0]==200
    assert result(i,2)[0]==409
    assert review(r,action(r,'recheck',revision=2,rectification_id=i,decision='invalid'))[0]==400
    assert review(r,action(r,'recheck',revision=2,rectification_id=i,decision='fail',opinion='仍有残留，请重新清理'))[0]==200
    assert detail(r)[1]['review']['rectifications'][0]['status']=='assigned'
    assert result(i,3,text='重新清理并检查完成')[0]==200
    status,payload,_=review(r,action(r,'recheck',revision=4,rectification_id=i,decision='pass'))
    assert status==200 and payload['review']['usage']['status']=='rectification'
    assert payload['review']['rectifications'][0]['resolved_at']
    assert review(r,action(r,'assign',revision=5,rectification_id=i,assignee=operator))[0]==409
    # Assigned people receive only their own tasks/history, not the whole usage or another person's issues.
    task_list=teacher.request('/api/rectifications/me')[1]['rectifications']
    assert len([t for t in task_list if t['rectification']['id']==j])==1
    assert not any(t['rectification']['id']==i for t in task_list)
    assert all('usage' not in t for t in task_list)
    # Reassigning a pending result preserves its history and requires the new assignee to submit again.
    assert result(j,5,client=teacher)[0]==200
    status,payload,_=review(r,action(r,'assign',revision=6,rectification_id=j,assignee=dict(role='student',id=oid)))
    assert status==200 and payload['review']['rectifications'][1]['result'] is None
    assert result(j,7,client=teacher)[0]==404
    assert not any(t['rectification']['id']==j for t in teacher.request('/api/rectifications/me')[1]['rectifications'])
    assert result(j,7,text='重新整理线缆并固定',client=other)[0]==200
    sql(f"UPDATE laboratories SET status='disabled' WHERE id={lab}; UPDATE equipment SET status='disabled' WHERE id={device}")
    status,payload,_=review(r,action(r,'recheck',revision=8,rectification_id=j,decision='pass'))
    assert status==200,payload
    final=payload['review']
    assert final['usage']['status']=='completed' and final['usage']['review_revision']==9
    assert all(issue['status']=='resolved' for issue in final['rectifications'])
    assert [event['action'] for event in final['history']]==['rectify','result','recheck_fail','result','recheck_pass','result','assign','result','recheck_pass']
    assert final['history'][6]['details']['previous_result']=='已完成整改'
    assert final['history'][2]['details']['opinion']=='仍有残留，请重新清理'
    assert sql(f'SELECT status FROM laboratories WHERE id={lab}')=='disabled'
    assert sql(f'SELECT status FROM equipment WHERE id={device}')=='disabled'
    assert result(j,9,client=other)[0]==409
    print('PASS T-019 multi-person assignment, typed identity, result privacy, repeated recheck, reassignment history and all-issues closure without resource restoration')

    # A teacher who becomes an administrator still cannot accept their own usage.
    self_booking=booking(teacher_owner=True)
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={tid}; INSERT INTO administrator_labs VALUES({tid},{lab})")
    self_admin=type(student)()
    try:
        assert self_admin.request('/local/login',dict(account='teacher-a',password='Teacher-päss-42'))[0]==200
        assert detail(self_booking,self_admin)[1]['can_review'] is False
        assert review(self_booking,action(self_booking),self_admin)[0]==403
        assert review(self_booking,action(self_booking,'rectify',issues=issues),self_admin)[0]==403
        # Student/local account numeric IDs overlap but represent different people.
        if tid==sid:
            cross=booking()
            assert review(cross,action(cross),self_admin)[0]==200
    finally:
        sql(f"DELETE FROM administrator_labs WHERE account_id={tid} AND lab_id={lab}; UPDATE local_accounts SET role='teacher' WHERE id={tid}")
    assert review(self_booking,action(self_booking),teacher)[0]==403
    sql(f'DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}')
    assert queue()[0]==403 and detail(self_booking)[0]==403 and review(self_booking,action(self_booking))[0]==403
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    print('PASS T-019 self-acceptance after role changes, role namespace isolation and live management revocation')

    candidate=booking()
    with ThreadPoolExecutor(2) as pool:
        pending=[pool.submit(review,candidate,action(candidate),client) for client in (admin,second)]
        assert sorted(task.result(timeout=10)[0] for task in pending)==[200,409]
    assert len(detail(candidate)[1]['review']['history'])==1
    candidate=booking()
    holder=subprocess.Popen(psql+['-At'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        holder.stdin.write(f"BEGIN; SELECT id FROM laboratories WHERE id={lab} FOR UPDATE; DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}; SELECT 'READY';\n");holder.stdin.flush()
        while holder.stdout.readline().strip()!='READY':
            if holder.poll() is not None:raise RuntimeError(holder.stderr.read())
        with ThreadPoolExecutor(1) as pool:
            pending=pool.submit(review,candidate,action(candidate))
            for _ in range(100):
                if int(sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%review_usage%'") or 0):break
                time.sleep(.02)
            else:raise AssertionError('Review did not wait for administrator revocation')
            holder.communicate('COMMIT;\n',timeout=5)
            assert pending.result(timeout=10)[0]==403
    finally:
        if holder.poll() is None:holder.kill();holder.communicate(timeout=5)
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    original=detail(candidate)[1]['review']
    sql("CREATE FUNCTION reject_review_event() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'test history unavailable'; END; $$; CREATE TRIGGER reject_review BEFORE INSERT ON usage_review_events FOR EACH ROW EXECUTE FUNCTION reject_review_event()")
    try:
        assert review(candidate,action(candidate))[0]==503
        assert detail(candidate)[1]['review']==original
        assert review(candidate,action(candidate,'rectify',issues=issues))[0]==503
        assert detail(candidate)[1]['review']==original
    finally:
        sql('DROP TRIGGER reject_review ON usage_review_events; DROP FUNCTION reject_review_event()')
    print('PASS T-019 concurrent decisions, fresh authorization after lock wait and atomic status/task/history rollback')
