"""PB-04 assertions for the real HTTP routes and isolated PostgreSQL database."""

import subprocess
from urllib.parse import urlencode


def check_resource_details(browser, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-Atc', statement], text=True).strip()

    tomorrow = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date + 1")
    today = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date")
    yesterday = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date - 1")
    sql("INSERT INTO laboratories(code,name,location,purpose,status,access_requirement) VALUES "
        "('DETAIL-A','详情实验室','实验楼 501','时段测试','active','须完成安全培训并获得实验室准入'),"
        "('DETAIL-B','关闭实验室','实验楼 502','状态测试','disabled','须获得准入'),"
        "('DETAIL-C','混合设备实验室','实验楼 503','停用测试','active','须获得准入')")
    sql("INSERT INTO equipment(code,name,laboratory_id,purpose,status,qualification_requirement) "
        "SELECT v.code,v.name,l.id,'科研教学',v.status,'须完成仪器培训并获得设备或类别资格' "
        "FROM (VALUES ('DETAIL-E1','仪器甲','DETAIL-A','active'),"
        "('DETAIL-E2','仪器乙','DETAIL-A','active'),('DETAIL-E3','仪器丙','DETAIL-B','active'),"
        "('DETAIL-E4','仪器丁','DETAIL-C','disabled'),('DETAIL-E5','仪器戊','DETAIL-C','active')) "
        "AS v(code,name,lab_code,status) JOIN laboratories l ON l.code=v.lab_code")
    labs = {code: sql(f"SELECT id FROM laboratories WHERE code='DETAIL-{code}'") for code in ['A','B','C']}
    devices = {i: sql(f"SELECT id FROM equipment WHERE code='DETAIL-E{i}'") for i in range(1,6)}
    sql(f"INSERT INTO laboratory_openings SELECT id,'{tomorrow}',540,720 FROM laboratories WHERE code LIKE 'DETAIL-%'")
    sql(f"INSERT INTO laboratory_openings SELECT id,'{tomorrow}',780,1020 FROM laboratories WHERE code LIKE 'DETAIL-%'")
    sql(f"INSERT INTO equipment_openings SELECT id,'{tomorrow}',510,690 FROM equipment WHERE code LIKE 'DETAIL-%'")
    sql(f"INSERT INTO equipment_openings SELECT id,'{tomorrow}',780,1080 FROM equipment WHERE code LIKE 'DETAIL-%'")
    owner = sql("SELECT id FROM local_accounts WHERE account='teacher-a'")

    def reserve(equipment_id, laboratory_id, start, end, status='confirmed'):
        sql("INSERT INTO reservations(equipment_id,laboratory_id,local_account_id,booking_date,start_minute,end_minute,status) "
            f"VALUES({equipment_id or 'NULL'},{laboratory_id or 'NULL'},{owner},'{tomorrow}',{start},{end},'{status}')")

    reserve(devices[1], None, 570, 600)
    reserve(devices[2], None, 630, 660)
    reserve(None, labs['A'], 840, 900)
    reserve(devices[1], None, 900, 960, 'cancelled')
    reserve(devices[3], None, 600, 630)

    def detail(kind, resource_id, date=tomorrow, client=browser):
        status, payload, headers = client.request(f'/api/resources/{kind}/{resource_id}?' + urlencode({'date':date}))
        assert status == 200, payload
        assert headers['Cache-Control'] == 'no-store'
        assert payload['date'] == date and payload['timezone'] == 'Asia/Shanghai'
        assert len(payload['slots']) == 48
        return payload

    payload = detail('equipment', devices[1])
    assert payload['resource']['code'] == 'DETAIL-E1'
    assert payload['resource']['location'] == '实验楼 501'
    assert payload['resource']['laboratory']['id'] == labs['A']
    assert payload['conditions']['laboratory_access'] == '须完成安全培训并获得实验室准入'
    assert payload['conditions']['equipment_qualification'] == '须完成仪器培训并获得设备或类别资格'
    slots = {slot['start_minute']:slot for slot in payload['slots']}
    for minute, state in [(0,'not_open'),(510,'not_open'),(540,'free'),(570,'occupied'),
                          (600,'free'),(630,'free'),(690,'not_open'),(750,'not_open'),
                          (780,'free'),(810,'free'),(840,'occupied'),(870,'occupied'),
                          (900,'free'),(990,'free'),(1020,'not_open')]:
        assert slots[minute]['status'] == state, (minute,slots[minute])
        assert slots[minute]['selectable'] == (state == 'free')
    assert payload['slots'][0]['start_time'] == '00:00'
    assert payload['slots'][-1]['end_time'] == '24:00'
    assert all(s['end_minute'] - s['start_minute'] == 30 for s in payload['slots'])
    assert all('owner' not in s and 'student_id' not in s and 'local_account_id' not in s for s in payload['slots'])
    assert detail('equipment',devices[2])['slots'][19]['status'] == 'free'
    room = detail('laboratory',labs['A'])
    assert room['slots'][19]['status'] == 'occupied'  # Instrument A prevents whole-room use.
    assert room['slots'][21]['status'] == 'occupied'  # Instrument B also prevents whole-room use.
    assert room['slots'][20]['status'] == 'free'  # An unrelated laboratory does not interfere.
    assert room['slots'][23]['status'] == 'free'  # Whole-room opening does not require all instrument openings.
    print('PASS PB-04 resource/conditions detail, 48 half-hour slots, opening intersection, adjacent boundaries, cancelled reservations and bidirectional room/device occupancy')

    for kind, resource_id, reason in [
        ('laboratory',labs['B'],'实验室已关闭'),
        ('equipment',devices[3],'实验室已关闭'),
        ('equipment',devices[4],'设备已停用'),
        ('laboratory',labs['C'],'室内有停用设备'),
    ]:
        states = detail(kind,resource_id)['slots']
        assert all(s['status']=='disabled' and not s['selectable'] and reason in s['reason'] for s in states)
    assert detail('equipment',devices[5])['slots'][18]['status'] == 'free'
    sql(f"INSERT INTO laboratory_openings VALUES ({labs['A']},'{yesterday}',0,1440)")
    sql(f"INSERT INTO equipment_openings VALUES ({devices[1]},'{yesterday}',0,1440)")
    past = detail('equipment',devices[1],yesterday)['slots']
    assert all(s['status']=='free' and not s['selectable'] and '已开始或已结束' in s['reason'] for s in past)
    assert all(s['status']=='not_open' for s in detail('equipment',devices[1],'2032-02-29')['slots'])
    default = browser.request(f'/api/resources/equipment/{devices[1]}')[1]
    assert default['date'] == today
    print('PASS PB-04 lab shutdown, disabled equipment/whole-room restrictions, peer equipment independence, past selection denial, default Shanghai date and leap dates')

    for query in ['date=2030-02-29','date=2030-04-31','date=0000-01-01','date=2030-13-01','date=tomorrow','date=2030-1-01']:
        assert browser.request(f'/api/resources/equipment/{devices[1]}?{query}')[0] == 400
    assert browser.request('/api/resources/unknown/1')[0] == 400
    assert browser.request('/api/resources/equipment/not-an-id')[0] == 400
    assert browser.request('/api/resources/equipment/999999')[0] == 404
    assert type(browser)().request(f'/api/resources/equipment/{devices[1]}')[0] == 401
    teacher = type(browser)()
    assert teacher.request('/local/login', {'account':'teacher-a','password':'Teacher-päss-42'})[0] == 200
    teacher_slots = detail('equipment',devices[1],client=teacher)['slots']
    assert not teacher_slots[21]['selectable'] and '已有的预约' in teacher_slots[21]['reason']
    assert not teacher_slots[20]['selectable'] and '已有的预约' in teacher_slots[20]['reason']
    assert teacher_slots[22] == payload['slots'][22]
    sql('ALTER TABLE laboratory_openings RENAME TO laboratory_openings_unavailable')
    try:
        assert browser.request(f'/api/resources/equipment/{devices[1]}')[0] == 503
    finally:
        sql('ALTER TABLE laboratory_openings_unavailable RENAME TO laboratory_openings')
    print('PASS PB-04 and T-033 personal slot occupancy, unauthenticated/missing resource/invalid date handling and database error')
