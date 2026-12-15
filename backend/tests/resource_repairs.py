"""T-023 repair reviews through the real HTTP routes and PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
import subprocess


def check_resource_repairs(student, psql):
    def sql(query):
        return subprocess.check_output(psql + ['-qAtc', query], text=True).strip()

    admin, reviewer, outsider = [type(student)() for _ in range(3)]
    for client, account, password in [
        (admin, 'admin-a', 'Admin-pass-42'),
        (reviewer, 'admin-b', 'Admin-pass-43'),
        (outsider, 'admin-none', 'Admin-pass-44'),
    ]:
        assert client.request('/local/login', dict(account=account, password=password))[0] == 200
    aid = admin.request('/me')[1]['user']['id']
    reviewer_id = reviewer.request('/me')[1]['user']['id']
    sid = student.request('/me')[1]['user']['id']
    lab = sql("INSERT INTO laboratories(code,name) VALUES('REPAIR-LAB','维修测试室') RETURNING id")
    device = sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('REPAIR-E1','维修测试设备',{lab}) RETURNING id")
    other = sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES('REPAIR-E2','另一台维修测试设备',{lab}) RETURNING id")
    tomorrow = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date + 13")
    sql(f"""
        INSERT INTO administrator_labs VALUES({aid},{lab}),({reviewer_id},{lab});
        INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES({lab},{sid});
        INSERT INTO laboratory_openings VALUES({lab},'{tomorrow}',540,720);
        INSERT INTO equipment_openings VALUES({device},'{tomorrow}',540,720),({other},'{tomorrow}',540,720);
    """)

    def create(target_type, target_id):
        status, payload, _ = admin.request('/api/faults', dict(
            resource_type=target_type, resource_id=target_id, description='故障复现，需检查。'))
        assert status == 201, payload
        return payload['fault']

    def update(fault, operation, client=admin, **fields):
        return client.request(f"/api/admin/labs/{lab}/faults/{fault['id']}/{operation}",
                              dict(revision=fault['revision'], **fields))

    def read(fault):
        return admin.request(f"/api/faults/{fault['id']}")[1]['fault']

    def confirm(fault):
        status, preview, _ = admin.request(f"/api/admin/labs/{lab}/faults/{fault['id']}/impact")
        assert status == 200, preview
        status, payload, _ = update(
            fault, 'verify', decision='disable', opinion='确认故障，安排维修。',
            resource_status=preview['resource_status'],
            cancel_reservation_ids=preview['impact']['cancel_reservation_ids'],
            retain_reservation_ids=preview['impact']['retain_reservation_ids'])
        assert status == 200, payload
        assert payload['fault']['repair'] is None
        return payload['fault']

    def record(fault, result='更换损坏部件。'):
        status, payload, _ = update(fault, 'repair', responsible_person=' 王工 ', result=result)
        assert status == 200, payload
        updated = payload['fault']
        assert updated['revision'] == fault['revision'] + 1
        assert updated['status'] == 'pending_review'
        assert updated['repair']['status'] == 'pending_review'
        assert updated['repair']['recorded_by']['id'] == aid
        assert updated['repair']['recorded_at']
        assert updated['repair']['responsible_person'] == '王工'
        return updated

    def review(fault, decision='pass', opinion='功能和安全检查均通过。'):
        status, payload, _ = update(fault, 'repair-review', reviewer,
                                    decision=decision, opinion=opinion)
        assert status == 200, payload
        updated = payload['fault']
        assert updated['revision'] == fault['revision'] + 1
        assert updated['repair']['reviewed_by']['id'] == reviewer_id
        assert updated['repair']['reviewed_at']
        assert updated['repair']['review_opinion'] == opinion
        return updated

    def reserve(equipment):
        return student.request('/api/reservations/equipment', dict(
            equipment_id=equipment, date=tomorrow, start_minute=540, end_minute=600))

    status, booked, _ = reserve(device)
    assert status == 201, booked
    booking = booked['reservation']['id']
    fault = create('equipment', device)
    assert update(fault, 'repair', responsible_person='王工', result='检查')[0] == 409
    fault = confirm(fault)
    original = fault
    cancelled = student.request(f'/api/reservations/{booking}')[1]['reservation']
    assert cancelled['status'] == 'cancelled'
    for client in [student, outsider]:
        assert update(fault, 'repair', client, responsible_person='王工', result='检查')[0] == 403
    assert update(fault, 'repair', type(student)(), responsible_person='王工', result='检查')[0] == 401
    assert update(fault, 'repair', responsible_person='\t\n', result='检查')[0] == 400
    assert update(fault, 'repair', responsible_person='王工', result=True)[0] == 400
    assert update(fault, 'repair-review', decision='pass', opinion='通过')[0] == 409
    assert update(fault, 'archive')[0] == 409
    assert update(fault, 'start', outsider)[0] == 403
    fault = update(fault, 'start')[1]['fault']
    assert fault['status'] == 'processing' and fault['history'][-1]['action'] == 'start'
    assert update(fault, 'start')[0] == 409
    fault = record(fault)
    assert update(fault, 'archive')[0] == 409
    assert fault['resource']['status'] == 'disabled'
    assert update(original, 'repair-review', decision='pass', opinion='版本过期')[0] == 409
    assert update(fault, 'repair', responsible_person='王工', result='重复提交')[0] == 409
    fault = review(fault, 'fail', '负载测试仍不稳定。')
    assert fault['status'] == 'processing'
    assert fault['repair']['status'] == 'rejected'
    assert fault['resource']['status'] == 'disabled' and reserve(device)[0] == 409
    fault = record(fault, '重新接线并完成负载测试。')
    assert fault['repair']['reviewed_by'] is None
    assert fault['repair']['review_opinion'] is None
    assert fault['history'][-3]['details']['result'] == '更换损坏部件。'
    assert fault['history'][-2]['details']['opinion'] == '负载测试仍不稳定。'
    print('PASS T-023 scoped repair, required result, stale revision, rejection and repair history')

    same_target = record(confirm(create('equipment', device)))
    other_fault = confirm(create('equipment', other))
    lab_fault = record(confirm(create('laboratory', lab)))
    fault = review(fault)
    assert fault['repair']['status'] == 'passed'
    assert fault['resource']['status'] == 'disabled'
    assert fault['history'][-1]['details']['resource_restored'] is False

    same_target = read(same_target)
    sql("""
        CREATE FUNCTION reject_repair_review_event() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.action='repair_review' THEN RAISE EXCEPTION 'test history failure'; END IF;
            RETURN NEW;
        END; $$;
        CREATE TRIGGER reject_repair_review BEFORE INSERT ON fault_events
        FOR EACH ROW EXECUTE FUNCTION reject_repair_review_event();
    """)
    try:
        assert update(same_target, 'repair-review', reviewer, decision='pass', opinion='通过')[0] == 503
        assert read(same_target) == same_target
    finally:
        sql('DROP TRIGGER reject_repair_review ON fault_events; DROP FUNCTION reject_repair_review_event()')

    with ThreadPoolExecutor(2) as pool:
        decisions = [
            pool.submit(update, same_target, 'repair-review', client, decision='pass', opinion='通过')
            for client in [admin, reviewer]
        ]
        results = [pending.result(timeout=10) for pending in decisions]
    assert sorted(result[0] for result in results) == [200, 409], results
    restored = read(same_target)
    assert restored['repair']['status'] == 'passed'
    assert restored['resource']['status'] == 'active'
    assert restored['resource']['laboratory_status'] == 'disabled'
    assert restored['history'][-1]['details']['resource_restored'] is True
    assert reserve(device)[0] == 409
    assert sum(event['action'] == 'repair_review' for event in restored['history']) == 1

    lab_fault = review(lab_fault)
    assert lab_fault['resource']['status'] == 'active'
    assert read(other_fault)['resource']['status'] == 'disabled'
    assert reserve(other)[0] == 409
    assert student.request('/api/reservations/laboratory', dict(
        laboratory_id=lab, date=tomorrow, start_minute=600, end_minute=630,
        purpose='验证故障设备阻止整室预约', participants=[]))[0] == 409
    assert student.request(f'/api/reservations/{booking}')[1]['reservation'] == cancelled
    assert any(item['reservation_id'] == booking
               for item in student.request('/api/reservations/me')[1]['notifications'])
    status, replacement, _ = reserve(device)
    assert status == 201 and replacement['reservation']['id'] != booking, replacement
    print('PASS T-023 atomic review and restoration, overlapping faults, independent lab/device states and unchanged cancellation')

    assert restored['status'] == 'resolved'
    assert update(restored, 'archive', outsider)[0] == 403
    assert update(restored, 'archive', student)[0] == 403
    assert update(same_target, 'archive')[0] == 409
    archived = update(restored, 'archive', reviewer)[1]['fault']
    assert archived['status'] == 'archived' and archived['repair'] == restored['repair']
    assert archived['history'][-1]['action'] == 'archive'
    assert archived['history'][-1]['actor']['id'] == reviewer_id
    for operation in ('archive', 'start', 'handling', 'verify', 'repair', 'repair-review'):
        assert update(archived, operation)[0] == 409
    for path in ('/api/faults/me', f'/api/admin/labs/{lab}/faults'):
        records = admin.request(path + '?status=archived')[1]['faults']
        assert [item['id'] for item in records] == [archived['id']]
    again = create('equipment', device)
    assert again['id'] != archived['id'] and again['status'] == 'reported'
    assert update(again, 'archive')[0] == 409
    dismissed = update(again, 'verify', decision='dismiss', opinion='检查正常')[1]['fault']
    assert update(dismissed, 'archive')[1]['fault']['status'] == 'archived'
    assert read(archived) == archived
    print('PASS fault processing, archive permissions, read-only history and independent recurrence')
