"""PB-03 assertions executed inside the isolated HTTP integration environment."""

from pathlib import Path
import subprocess
from urllib.parse import urlencode


def check_resources(browser, student_browser, psql):
    # Existing PB-02 laboratories retain their IDs and get empty metadata defaults.
    def sql(statement):
        return subprocess.check_output(psql + ['-Atc', statement], text=True).strip()

    assert sql("SELECT location || ':' || purpose || ':' || status FROM laboratories WHERE code='LAB-A'") == '::active'
    sql("INSERT INTO laboratories(code,name,location,purpose,status) VALUES "
        "('QUERY-A','物理实验室','实验楼 A201','物理教学','active'),"
        "('QUERY-B','材料实验室','实验楼 B305','材料分析','active'),"
        "('QUERY-C','光学实验室','实验楼 C401','光学测量','disabled')")
    sql("INSERT INTO equipment(code,name,laboratory_id,purpose,status) "
        "SELECT v.code,v.name,l.id,v.purpose,v.status FROM (VALUES "
        "('QUERY-E1','数字示波器','QUERY-A','波形测量','active'),"
        "('QUERY-E2','数字示波器','QUERY-B','测试电路','active'),"
        "('QUERY-E3','扫描电子显微镜','QUERY-B','表面形貌','disabled'),"
        "('QUERY-E4','激光干涉仪','QUERY-C','光程测量','active'),"
        "('QUERY-E5','Scope 50%_O''Brien','QUERY-A','校准','active')"
        ") AS v(code,name,lab_code,purpose,status) JOIN laboratories l ON l.code=v.lab_code")
    status, payload, headers = student_browser.request('/api/labs')
    assert status == 200 and payload['laboratories'] == [], payload
    assert headers['Cache-Control'] == 'no-store'
    teacher = type(browser)()
    assert teacher.request('/local/login', {'account': 'teacher-a', 'password': 'Teacher-päss-42'})[0] == 200
    labs = {lab['code']: lab['id'] for lab in teacher.request('/api/labs')[1]['laboratories']}

    def search(client=teacher, **filters):
        status, payload, headers = client.request('/api/resources?' + urlencode(filters))
        assert status == 200, payload
        assert headers['Cache-Control'] == 'no-store'
        return payload['resources']

    all_resources = search()
    assert len(all_resources) == 10
    assert {r['type'] for r in all_resources} == {'laboratory', 'equipment'}
    assert len({(r['type'], r['id']) for r in all_resources}) == 10
    assert len(search(name='实验室')) == 5
    matches = search(name='  示波器  ')
    assert len(matches) == 2
    assert {r['laboratory']['code'] for r in matches} == {'QUERY-A', 'QUERY-B'}
    resource = search(lab_id=labs['QUERY-A'], name='示波器')[0]
    assert resource['location'] == '实验楼 A201' and resource['purpose'] == '波形测量'
    assert resource['status'] == 'active'
    assert resource['laboratory'] == dict(id=labs['QUERY-A'], code='QUERY-A', name='物理实验室', status='active')
    assert resource['code'] == 'QUERY-E1' and resource['type'] == 'equipment'
    assert len(search(lab_id=labs['QUERY-A'])) == 3
    assert search(name='没有这样的资源') == []
    assert search(lab_id=labs['QUERY-B'], name='激光') == []
    assert search(lab_id='999999') == []
    assert len(search(name=' \t ')) == 10
    assert search(name="scope 50%_o'brien")[0]['code'] == 'QUERY-E5'
    assert len(search(name='%')) == 1
    assert len(search(name='_')) == 1
    disabled = search(name='显微镜')[0]
    assert disabled['status'] == 'disabled' and disabled['laboratory']['status'] == 'active'
    closed_lab = search(lab_id=labs['QUERY-C'])
    assert len(closed_lab) == 2 and all(r['laboratory']['status'] == 'disabled' for r in closed_lab)
    assert [r['status'] for r in closed_lab] == ['disabled', 'active']
    for lab_id in ['abc', '-1', '1 OR 1=1', '9' * 19]:
        assert student_browser.request('/api/resources?' + urlencode({'lab_id': lab_id}))[0] == 400
    print('PASS PB-03 cross-lab room/equipment search, combined filters, literal names, metadata, empty results and operating states')
    sid = student_browser.request('/me')[1]['user']['id']
    qualified = sql("SELECT id FROM equipment WHERE code='QUERY-E2'")
    sql("INSERT INTO equipment_categories(code,name) VALUES('QUERY-CAT','查询测试类别')")
    category = sql("SELECT id FROM equipment_categories WHERE code='QUERY-CAT'")
    sql(f"UPDATE equipment SET category_id={category},qualification_requirement='须培训' WHERE id={qualified}")
    sql(f"INSERT INTO equipment_qualifications(category_id,student_id,laboratory_id) VALUES({category},{sid},{labs['QUERY-B']})")
    assert search(student_browser, name='示波器') == []
    sql(f"INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES "
        f"({labs['QUERY-A']},{sid}),({labs['QUERY-B']},{sid}),({labs['QUERY-C']},{sid})")
    assert {row['code'] for row in search(student_browser)} == {'QUERY-A','QUERY-E1','QUERY-E2','QUERY-E5'}
    assert [row['code'] for row in search(student_browser,lab_id=labs['QUERY-B'],name='示波器')] == ['QUERY-E2']
    assert {row['code'] for row in student_browser.request('/api/labs')[1]['laboratories']} == {'QUERY-A','QUERY-B'}
    sql(f"DELETE FROM equipment_qualifications WHERE category_id={category} AND student_id={sid}")
    assert search(student_browser,lab_id=labs['QUERY-B']) == []
    assert {row['code'] for row in student_browser.request('/api/labs')[1]['laboratories']} == {'QUERY-A'}
    sql(f"INSERT INTO equipment_qualifications(equipment_id,student_id) VALUES({qualified},{sid})")
    assert [row['code'] for row in search(student_browser,lab_id=labs['QUERY-B'],name='示波器')] == ['QUERY-E2']
    print('PASS T-035 student resource and lab filters enforce live admission, device/category qualifications and operating state')

    anonymous = type(browser)()
    assert anonymous.request('/api/labs')[0] == 401
    assert anonymous.request('/api/resources')[0] == 401
    assert {r['code'] for r in search(teacher)} == {r['code'] for r in all_resources}
    assert teacher.request('/api/admin/labs')[0] == 403
    admin = type(browser)()
    assert admin.request('/local/login', {'account': 'admin-none', 'password': 'Admin-pass-44'})[0] == 200
    assert search(admin) == all_resources
    assert admin.request('/api/admin/labs')[1]['laboratories'] == []
    assert admin.request('/api/admin/labs/' + labs['QUERY-A'])[0] == 403
    assert teacher.request('/logout', {})[0] == 200
    assert teacher.request('/api/resources')[0] == 401
    print('PASS PB-03 authenticated student/teacher catalog, administrator read scope separate from management, logout denial')

    sql('ALTER TABLE equipment RENAME TO equipment_unavailable')
    try:
        status, payload, _ = student_browser.request('/api/resources')
        assert status == 503 and 'message' in payload
    finally:
        sql('ALTER TABLE equipment_unavailable RENAME TO equipment')
    sql('ALTER TABLE laboratories RENAME TO laboratories_unavailable')
    try:
        assert student_browser.request('/api/labs')[0] == 503
    finally:
        sql('ALTER TABLE laboratories_unavailable RENAME TO laboratories')
    print('PASS PB-03 database failure is an error instead of a misleading empty result')

    database = Path(__file__).resolve().parents[2] / 'database'
    for _ in range(2):
        subprocess.run(psql + ['-f', str(database / 'schema.sql'), '-f', str(database / 'seed.sql')],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert sql("SELECT count(*) FROM laboratories WHERE code LIKE 'DEMO-%'") == '3'
    assert sql("SELECT count(*) FROM equipment WHERE code LIKE 'DEMO-%'") == '4'
    assert sql("SELECT name FROM laboratories WHERE code='LAB-A'") == '实验室甲'
    print('PASS PB-02 schema upgrade preserves laboratories; repeat schema/optional demo seed does not duplicate records')
