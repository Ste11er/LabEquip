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
    platform = type(student)()
    status, response, _ = platform.request('/local/login',{'account':'platform-a','password':'Platform-pass-42'})
    assert status == 200 and response['user']['platform_admin'] is True
    all_labs = platform.request('/api/admin/labs')[1]['laboratories']
    assert {lab,other} <= {item['id'] for item in all_labs}
    assert not read()['can_assign_managers'] and read(platform)['can_assign_managers']
    assert save('managers',{'ids':[a,b],'platform_admin':True})[0]==403
    assert save('managers',{'ids':[teacher_id]},platform)[0]==400
    assert save('managers',{'ids':[a,b]},platform)[0]==200
    second = type(student)()
    second.request('/local/login',{'account':'admin-b','password':'Admin-pass-43'})
    assert second.request(path)[0]==200
    assert save('managers',{'ids':[b]},platform)[0]==200
    assert admin.request(path)[0]==403
    assert save('laboratory',form)[0]==403
    assert save('managers',{'ids':[a,b]},second)[0]==403
    assert save('managers',{'ids':[a,b]},platform)[0]==200
    other_path=f'/api/admin/labs/{other}'
    assert platform.request(other_path+'/archives/laboratory',dict(form,name='平台维护档案'))[0]==200
    assert platform.request(other_path+'/faults')[0]==200
    assert platform.request(other_path+'/reservations')[0]==200
    assert platform.request(other_path+'/handovers')[0]==200
    platform_id=response['user']['id']
    sql(f"UPDATE local_accounts SET platform_admin=false WHERE id={platform_id}")
    assert platform.request(other_path+'/archives')[0]==403
    assert save('managers',{'ids':[a,b]},platform)[0]==403
    sql(f"UPDATE local_accounts SET platform_admin=true WHERE id={platform_id}")
    sql(f"UPDATE local_accounts SET role='teacher' WHERE id={a}")
    assert admin.request(path)[0]==403
    sql(f"UPDATE local_accounts SET role='administrator' WHERE id={a}")
    before = read()['laboratory']['name']
    sql('ALTER TABLE resource_archive_history RENAME TO archive_history_unavailable')
    assert save('laboratory',dict(form,name='不能保存的名称'))[0]==503
    assert sql(f'SELECT name FROM laboratories WHERE id={lab}')==before
    sql('ALTER TABLE archive_history_unavailable RENAME TO resource_archive_history')
    print('PASS PB-02 live manager/role checks, relationship edits, tenant isolation and history failure rolls back archive write')

    enroll = f'/api/admin/labs/{lab}/conditions/student'
    candidate = {'campus_id':'000042','name':'预录学生'}
    assert student.request(enroll,candidate)[0]==403
    assert admin.request(other_path+'/conditions/student',candidate)[0]==403
    assert admin.request(enroll,dict(candidate,name=' '))[0]==400
    assert admin.request(enroll,candidate)[0]==200
    assert admin.request(enroll,dict(candidate,name='不会覆盖已有姓名'))[0]==200
    assert platform.request(other_path+'/conditions/student',candidate)[0]==200
    assert sql("SELECT name FROM students WHERE campus_id='000042' AND last_login_at IS NULL")=='预录学生'
    assert sql("SELECT count(*) FROM laboratory_admissions a JOIN students s ON s.id=a.student_id WHERE s.campus_id='000042'")=='2'
    print('PASS T-034 live platform scope, platform-only grants, lab-scoped enrollment and idempotent existing student handling')

    def batch(rows, commit=False, client=admin):
        return save('equipment-import', dict(rows=rows, commit=commit), client)

    rows = [dict(item,code='IMPORT-01'), dict(item,code='IMPORT-02',name='批量入库设备')]
    assert batch(rows, client=student)[0] == 403
    assert admin.request(f'/api/admin/labs/{other}/archives/equipment-import', dict(rows=rows,commit=False))[0] == 403
    assert batch([], commit=False)[0] == 400
    invalid = [rows[0],dict(rows[0], code=' IMPORT-01 '),dict(rows[1],purchased_on='2026-02-30'),
               dict(item,code='ARCHIVE-OTHER'),dict(item,code='IMPORT-03',laboratory_id=other)]
    status, preview, _ = batch(invalid)
    assert status == 200 and [i['index'] for i in preview['issues']] == list(range(5)), preview
    assert batch(invalid,commit=True)[0] == 409
    assert sql("SELECT count(*) FROM equipment WHERE code LIKE 'IMPORT-%'") == '0'
    assert batch(rows)[1]['issues'] == []
    sql('ALTER TABLE resource_archive_history RENAME TO archive_history_unavailable')
    try:
        assert batch(rows,commit=True)[0] == 503
        assert sql("SELECT count(*) FROM equipment WHERE code LIKE 'IMPORT-%'") == '0'
    finally:
        sql('ALTER TABLE archive_history_unavailable RENAME TO resource_archive_history')
    status, receipt, _ = batch(rows,commit=True)
    assert status == 201 and receipt['count'] == 2, receipt
    summary = read()
    assert {e['code'] for e in summary['equipment'] if e['code'].startswith('IMPORT-')} == {'IMPORT-01','IMPORT-02'}
    assert {h['after_data']['code'] for h in summary['history'][:2]} == {'IMPORT-01','IMPORT-02'}
    assert all(h['actor_name']=='管理员甲' for h in summary['history'][:2])
    assert batch(rows,commit=True)[0] == 409
    print('PASS T-031 scoped equipment preview, row errors, atomic rollback and archive history for batch import')
