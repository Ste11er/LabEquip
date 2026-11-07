"""Archive maintenance acceptance via authenticated HTTP and real transactions."""
import json
import subprocess


def check_archives(student, psql):
    def sql(statement):
        return subprocess.check_output(psql + ['-Atc', statement], text=True).strip()
    sql("INSERT INTO administrator_labs SELECT a.id,l.id FROM local_accounts a CROSS JOIN laboratories l WHERE a.account='admin-a' AND l.code='LAB-A' ON CONFLICT DO NOTHING")
    lab = sql("SELECT id FROM laboratories WHERE code='LAB-A'")
    other = sql("SELECT id FROM laboratories WHERE code='LAB-B'")
    admin = type(student)()
    assert admin.request('/local/login', {'account':'admin-a','password':'Admin-pass-42'})[0] == 200
    path = f'/api/admin/labs/{lab}/archives'
    def read(client=admin):
        status, body, _ = client.request(path)
        assert status == 200, body
        return body
    def save(action, body, client=admin):
        return client.request(path+'/'+action, body)
    assert type(student)().request(path)[0] == 401
    assert student.request(path)[0] == 403
    teacher = type(student)()
    assert teacher.request('/local/login', {'account':'teacher-a','password':'Teacher-päss-42'})[0] == 200
    assert teacher.request(path)[0] == 403
    assert admin.request(f'/api/admin/labs/{other}/archives')[0] == 403
    assert admin.request('/api/admin/labs/invalid/archives')[0] == 400
    assert 'password' not in json.dumps(read())
    form = dict(name='档案实验室',location='实验楼 301',purpose='教学实验',responsible_person='实验室负责人')
    assert save('laboratory', form)[0] == 200
    assert read()['laboratory']['responsible_person'] == '实验室负责人'
    count = len(read()['history'])
    assert save('laboratory', dict(form,name=' '))[0] == 400
    assert len(read()['history']) == count
    item = dict(code='ARCHIVE-E1',name='示波器档案',model='DS-100',purchased_on='2026-01-10',accepted_on='2026-01-11',responsible_person='设备负责人',purpose='波形测量',qualification_requirement='培训合格')
    assert save('equipment', dict(item,accepted_on='2025-01-01'))[0] == 400
    assert save('equipment', dict(item,purchased_on='today'))[0] == 400
    assert save('equipment', dict(item,model=123))[0] == 400
    assert save('equipment', item)[0] == 200
    assert save('equipment', item)[0] == 409
    device = next(e for e in read()['equipment'] if e['code']=='ARCHIVE-E1')
    assert device['laboratory_id'] == lab and device['model'] == 'DS-100'
    resource = student.request(f"/api/resources/equipment/{device['id']}")[1]['resource']
    assert resource['responsible_person'] == item['responsible_person']
    assert resource['purchased_on'] == item['purchased_on']
    other_device = sql(f"INSERT INTO equipment(code,name,laboratory_id) VALUES ('ARCHIVE-OTHER','其他设备',{other}) RETURNING id").splitlines()[0]
    assert save('equipment',dict(item,id=other_device))[0] == 404
    before_count = len(read()['history'])
    edited = dict(item,id=device['id'],name='示波器新版名称',laboratory_id=other)
    assert save('equipment', edited)[0] == 200
    assert next(e for e in read()['equipment'] if e['id']==device['id'])['laboratory_id'] == lab
    history = read()['history'][0]
    assert history['before_data']['name']==item['name'] and history['after_data']['name']==edited['name']
    assert history['actor_name']=='管理员甲' and history['recorded_at']
    assert len(read()['history'])==before_count+1
    tomorrow = sql("SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date+1")
    teacher_id = teacher.request('/me')[1]['user']['id']
    booking = sql(f"INSERT INTO reservations(equipment_id,local_account_id,booking_date,start_minute,end_minute) VALUES ({device['id']},{teacher_id},'{tomorrow}',480,510) RETURNING id").splitlines()[0]
    assert save('equipment',dict(edited,qualification_requirement='不同要求'))[0] == 409
    assert sql(f"SELECT equipment_id FROM reservations WHERE id={booking}")==device['id']
    assert save('equipment',dict(edited,name='保留预约的新名称'))[0] == 200
    assert sql(f"SELECT status FROM reservations WHERE id={booking}")=='confirmed'
    print('PASS PB-02 archives create/edit, unique number, valid ownership/dates, history, public metadata and existing reservation protection')
    a = sql("SELECT id FROM local_accounts WHERE account='admin-a'")
    b = sql("SELECT id FROM local_accounts WHERE account='admin-b'")
    assert save('managers',{'ids':[teacher_id]})[0]==400
    assert save('managers',{'ids':[a,b]})[0]==200
    second = type(student)()
    second.request('/local/login',{'account':'admin-b','password':'Admin-pass-43'})
    assert second.request(path)[0]==200
    assert save('managers',{'ids':[b]})[0]==200
    assert admin.request(path)[0]==403
    assert save('laboratory',form)[0]==403
    assert save('managers',{'ids':[a,b]},second)[0]==200
    sql(f"UPDATE local_accounts SET role='teacher' WHERE id={a}")
    assert admin.request(path)[0]==403
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={a}")
    before = read()['laboratory']['name']
    sql('ALTER TABLE resource_archive_history RENAME TO archive_history_unavailable')
    assert save('laboratory',dict(form,name='不能保存的名称'))[0]==503
    assert sql(f'SELECT name FROM laboratories WHERE id={lab}')==before
    sql('ALTER TABLE archive_history_unavailable RENAME TO resource_archive_history')
    print('PASS PB-02 live manager/role checks, relationship edits, tenant isolation and history failure rolls back archive write')
