"""T-025 operating history through the HTTP API and PostgreSQL."""

import subprocess


def check_resource_history(student, psql):
    def sql(query):
        return subprocess.check_output(psql + ['-qAtc', query], text=True).strip()

    admin, outsider = type(student)(), type(student)()
    for client, account, password in [
        (admin, 'admin-a', 'Admin-pass-42'),
        (outsider, 'admin-none', 'Admin-pass-44'),
    ]:
        assert client.request('/local/login', dict(account=account, password=password))[0] == 200
    aid = admin.request('/me')[1]['user']['id']
    sid = student.request('/me')[1]['user']['id']
    lab = sql("INSERT INTO laboratories(code,name) VALUES('HISTORY-LAB','历史测试室') RETURNING id")
    sql(f'INSERT INTO administrator_labs VALUES({aid},{lab})')
    device, other = sql(f"""
        INSERT INTO equipment(code,name,laboratory_id)
        VALUES('HISTORY-E1','历史测试设备',{lab}),('HISTORY-E2','同室另一设备',{lab}) RETURNING id
    """).splitlines()
    repair_lab = sql("SELECT id FROM laboratories WHERE code='REPAIR-LAB'")
    foreign_device = sql("SELECT id FROM equipment WHERE code='REPAIR-E1'")

    booking = sql(f"""
        INSERT INTO reservations(equipment_id,student_id,booking_date,start_minute,end_minute)
        VALUES({device},{sid},'2026-10-27',0,60) RETURNING id
    """)
    usage = sql(f"""
        INSERT INTO usage_records(reservation_id,started_at,recorded_at,recorded_by,ended_at,submitted_at,submitted_by,status)
        SELECT {booking},'2026-10-26 16:05Z','2026-10-26 16:10Z',person,
            '2026-10-26 17:00Z','2026-10-26 17:02Z',person,'completed'
        FROM usage_review_person('student',{sid},{lab}) AS person RETURNING id
    """)
    issue = sql(f"""
        INSERT INTO usage_rectifications(usage_id,description,assignee,created_by,status)
        VALUES({usage},'补录检查结果',usage_review_person('student',{sid},{lab}),
            usage_review_person('administrator',{aid},{lab}),'resolved') RETURNING id
    """)
    sql(f"""
        INSERT INTO usage_review_events(usage_id,rectification_id,action,actor,details,recorded_at)
        VALUES
            ({usage},{issue},'recheck_pass',usage_review_person('administrator',{aid},{lab}),
                '{{"opinion":"复查通过"}}','2026-10-27 02:00Z'),
            ({usage},NULL,'accept',usage_review_person('administrator',{aid},{lab}),
                '{{"opinion":"同意验收"}}','2026-10-27 03:00Z');
        INSERT INTO reservations(laboratory_id,student_id,booking_date,start_minute,end_minute,status)
        VALUES({lab},{sid},'2026-10-27',120,180,'cancelled');
        INSERT INTO reservations(equipment_id,student_id,booking_date,start_minute,end_minute)
        VALUES({other},{sid},'2026-10-27',240,300);
        INSERT INTO resource_archive_history(laboratory_id,actor_id,action,after_data,recorded_at)
        VALUES
            ({lab},{aid},'laboratory','{{}}','2026-10-26 15:59:59Z'),
            ({lab},{aid},'equipment',jsonb_build_object('id',{device}),'2026-10-26 16:00Z'),
            ({lab},{aid},'laboratory','{{}}','2026-10-27 16:00Z');
    """)

    url = f'/api/admin/labs/{lab}/history'
    day = '?from=2026-10-27&to=2026-10-27'

    def history(path):
        status, payload, _ = admin.request(path)
        assert status == 200, payload
        assert payload['timezone'] == 'Asia/Shanghai'
        return payload

    assert type(student)().request(url)[0] == 401
    assert student.request(url)[0] == outsider.request(url)[0] == 403
    assert outsider.request(f'{url}?equipment_id={foreign_device}')[0] == 403
    assert admin.request(f'{url}?equipment_id={foreign_device}')[0] == 404
    for query in ['from=2026-02-30', 'from=2026-11-01&to=2026-10-27', 'equipment_id=-1', 'offset=-1']:
        assert admin.request(f'{url}?{query}')[0] == 400, query

    all_events = history(url + day)['events']
    assert {event['resource']['id'] for event in all_events if event['resource']['type'] == 'equipment'} == {device, other}
    payload = history(f'{url}{day}&equipment_id={device}')
    events = payload['events']
    assert payload['next_offset'] is None
    assert [(e['kind'], e['action']) for e in events] == [
        ('acceptance', 'accept'), ('rectification', 'recheck_pass'), ('reservation', 'scheduled'),
        ('handover', 'submitted'), ('usage', 'started'), ('archive', 'equipment'), ('reservation', 'scheduled'),
    ]
    acceptance, recheck, room, handover, started, archive, scheduled = events
    assert {e['usage_id'] for e in [acceptance, recheck, handover, started]} == {usage}
    assert {e['reservation_id'] for e in [acceptance, recheck, handover, started, scheduled]} == {booking}
    assert (acceptance['actor']['id'], recheck['rectification_id'], recheck['details']['description']) == (aid, issue, '补录检查结果')
    assert recheck['details']['handover_completed'] is False
    assert room['resource']['type'] == 'laboratory' and room['details']['status'] == 'cancelled'
    assert started['actor']['id'] == sid and started['details']['recorded_at'] == '2026-10-27 00:10:00'
    assert archive['occurred_at'] == scheduled['occurred_at'] == '2026-10-27 00:00:00'
    both_days = history(f'{url}?from=2026-10-27&to=2026-10-28&equipment_id={device}')['events']
    assert both_days[0]['occurred_at'] == '2026-10-28 00:00:00' and both_days[1:] == events
    print('PASS T-041 inclusive history range filters Shanghai event dates with equipment scope')

    repairs = history(f'/api/admin/labs/{repair_lab}/history?equipment_id={foreign_device}')['events']
    cancellation = next(e for e in repairs if e['action'] == 'cancelled')
    linked = [e for e in repairs if e['fault_id'] == cancellation['fault_id']]
    assert cancellation['reservation_id'] and cancellation['actor']['id'] == aid
    assert {'cancelled', 'report', 'disable', 'repair', 'repair_review'} <= {e['action'] for e in linked}
    assert any(e['kind'] == 'repair' and e['details'].get('responsible_person') == '王工' for e in linked)
    assert any(e['resource']['type'] == 'laboratory' for e in repairs)
    assert all(e['resource']['id'] == foreign_device for e in repairs if e['resource']['type'] == 'equipment')
    print('PASS T-025 scoped timeline, midnight bounds and linked archive, usage, rectification and repair events')

    review_lab = sql("SELECT id FROM laboratories WHERE code='REVIEW-LAB'")
    reviews = history(f'/api/admin/labs/{review_lab}/history')['events']
    closing = [e for e in reviews if e['action'] == 'recheck_pass']
    assert len(closing) == 2
    assert closing[0]['usage_id'] == closing[1]['usage_id']
    assert [e['details']['handover_completed'] for e in closing] == [True, False]
    print('PASS T-026 final rectification recheck marks the completed handover in history')

    sql(f"""
        INSERT INTO resource_archive_history(laboratory_id,actor_id,action,after_data,recorded_at)
        SELECT {lab},{aid},'laboratory','{{}}','2026-10-27 04:00Z' FROM generate_series(1,51)
    """)
    first = history(url + day)
    assert len(first['events']) == first['next_offset'] == 50
    last = history(f"{url}{day}&offset={first['next_offset']}")
    assert len(last['events']) == 1 + len(all_events) and last['next_offset'] is None
    combined = first['events'] + last['events']
    assert len({e['id'] for e in combined}) == len(combined)
    assert combined[51:] == all_events
    sql(f'DELETE FROM administrator_labs WHERE account_id={aid} AND lab_id={lab}')
    assert admin.request(url)[0] == 403
    print('PASS T-025 stable pagination and immediate scope revocation')
