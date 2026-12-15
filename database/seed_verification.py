"""Add an isolated batch of local accounts and interactive verification scenarios."""

from datetime import datetime
import json
import os
from pathlib import Path
import secrets
import subprocess
from zoneinfo import ZoneInfo

from create_local_account import password_fields, sql_literal

ROOT = Path(__file__).resolve().parents[1]


def json_sql(value):
    return sql_literal(json.dumps(value, ensure_ascii=False)) + '::jsonb'


def seed_sql(batch, accounts):
    account_inserts = []
    for key, account in accounts.items():
        salt, digest = password_fields(account['password'])
        values = ','.join(sql_literal(value) for value in (
            account['account'], account['name'],
            'administrator' if key == 'admin' else 'teacher', salt, digest))
        account_inserts.append(
            'INSERT INTO local_accounts(account,name,role,password_salt,password_hash) '
            f'VALUES ({values}) RETURNING id INTO {key};')
    # A valid PNG used only to verify attachment storage and display.
    photo = (
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGPQKb0HAAJQAYAdqL8jAAAAAElFTkSuQmCC'
    )
    checklist = [
        dict(id='power', label='电源已关闭', kind='boolean', required=True, photo_required=False),
        dict(id='bench', label='台面清理情况', kind='text', required=True, photo_required=True),
        dict(id='keys', label='钥匙交接说明', kind='text', required=False, photo_required=False),
    ]
    return f"""
BEGIN;
SET LOCAL standard_conforming_strings=on;
SET LOCAL TIME ZONE 'Asia/Shanghai';
CREATE TEMP TABLE seed_scenarios(label TEXT, reservation_id BIGINT, expectation TEXT);
CREATE TEMP TABLE seed_faults(label TEXT, fault_id BIGINT, expectation TEXT);
CREATE FUNCTION pg_temp.expect_response(response JSONB, expected INTEGER) RETURNS JSONB
LANGUAGE plpgsql AS $body$
BEGIN
    IF (response->>'http_status')::INTEGER IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'Verification seed expected %, received %',expected,response;
    END IF;
    RETURN response;
END; $body$;
DO $seed$
DECLARE
    prefix TEXT := {sql_literal(batch)};
    today DATE := (clock_timestamp() AT TIME ZONE 'Asia/Shanghai')::DATE;
    admin BIGINT; teacher BIGINT; assistant BIGINT; visitor BIGINT; promoted BIGINT;
    lab_a BIGINT; lab_b BIGINT; lab_c BIGINT; eq_a BIGINT; eq_b BIGINT; category BIGINT;
    device_target BIGINT; closure_device BIGINT;
    device_fault BIGINT; closure_fault BIGINT;
    future_room BIGINT; future_device BIGINT; retained_booking BIGINT;
    booking BIGINT; owner_id BIGINT; photo_id TEXT; issue_id TEXT;
    i INTEGER; response JSONB; owner JSONB; payload JSONB; impact JSONB;
    labels TEXT[] := ARRAY['待验收','待整改','两项整改','复查退回后重提','直接验收完成','整改后交接完成','负责人自行验收限制'];
    expectations TEXT[] := ARRAY[
        '管理员可直接验收或分派整改；结束检查含照片和“否”回答。',
        '教师在“我的整改”提交结果后，管理员才能复查。',
        '一项待复查、一项待整改；只通过第一项时仍不能完成交接。',
        '历史保留首次结果和退回意见；再次提交后等待复查。',
        '只读查看验收人、完成时间及验收意见。',
        '两项问题均已复查通过；历史保留完整处理链。',
        '晋升管理员账号只能查看本人交接；另一管理员可以处理。'];
BEGIN
    {chr(10).join(account_inserts)}
    INSERT INTO laboratories(code,name,location,purpose,responsible_person)
    VALUES(prefix||'-LAB-A','验证·基础物理实验室','教学楼 A201','电路与基础物理实验','演示管理员') RETURNING id INTO lab_a;
    INSERT INTO laboratories(code,name,location,purpose,responsible_person)
    VALUES(prefix||'-LAB-B','验证·材料分析实验室','实验楼 B305','材料检测与分析','演示管理员') RETURNING id INTO lab_b;
    INSERT INTO laboratories(code,name,location,purpose)
    VALUES(prefix||'-LAB-C','验证·关闭实验室','实验楼 C401','验证关闭及使用交接') RETURNING id INTO lab_c;
    INSERT INTO administrator_labs(account_id,lab_id) SELECT admin,id FROM laboratories WHERE id IN(lab_a,lab_b,lab_c);
    INSERT INTO administrator_labs VALUES(promoted,lab_a);
    INSERT INTO equipment_categories(code,name) VALUES(prefix||'-CAT','验证·分析仪器') RETURNING id INTO category;
    INSERT INTO equipment(code,name,laboratory_id,purpose,model,purchased_on,accepted_on,responsible_person)
    VALUES(prefix||'-EQ-01','验证·数字示波器',lab_a,'波形测量','DS-100',today-365,today-360,'演示教师') RETURNING id INTO eq_a;
    INSERT INTO equipment(code,name,laboratory_id,purpose,model)
    VALUES(prefix||'-EQ-02','验证·信号发生器',lab_a,'信号输出','SG-200') RETURNING id INTO eq_b;
    INSERT INTO equipment(code,name,laboratory_id,purpose,category_id,qualification_requirement)
    VALUES(prefix||'-EQ-03','验证·扫描电镜',lab_b,'材料形貌分析',category,'须取得分析仪器类别资格');
    INSERT INTO equipment(code,name,laboratory_id,purpose)
    VALUES(prefix||'-EQ-04','验证·数字示波器',lab_b,'材料电信号测量') RETURNING id INTO device_target;
    INSERT INTO equipment(code,name,laboratory_id,status,purpose)
    VALUES(prefix||'-EQ-05','验证·停用天平',lab_b,'disabled','验证设备停用状态');
    INSERT INTO equipment(code,name,laboratory_id,purpose)
    VALUES(prefix||'-EQ-06','验证·激光器',lab_c,'验证所属实验室已关闭') RETURNING id INTO closure_device;
    INSERT INTO laboratory_admissions(laboratory_id,local_account_id)
    SELECT l,a FROM unnest(ARRAY[lab_a,lab_b]) l CROSS JOIN unnest(ARRAY[teacher,assistant]) a;
    INSERT INTO laboratory_admissions(laboratory_id,local_account_id) VALUES(lab_a,promoted);
    INSERT INTO laboratory_admissions(laboratory_id,local_account_id) VALUES(lab_c,teacher);
    INSERT INTO equipment_qualifications(category_id,local_account_id,laboratory_id)
    SELECT DISTINCT category,teacher,laboratory_id FROM equipment WHERE category_id=category;
    INSERT INTO laboratory_openings(laboratory_id,opening_date,start_minute,end_minute)
    SELECT l,today+d,0,1440 FROM unnest(ARRAY[lab_a,lab_b,lab_c]) l CROSS JOIN generate_series(-7,30) d;
    INSERT INTO equipment_openings(equipment_id,opening_date,start_minute,end_minute)
    SELECT e.id,o.opening_date,o.start_minute,o.end_minute FROM equipment e
    JOIN laboratory_openings o ON o.laboratory_id=e.laboratory_id WHERE e.laboratory_id IN(lab_a,lab_b,lab_c);
    PERFORM pg_temp.expect_response(configure_usage_checklist(admin,lab_a,true,
        jsonb_build_object('revision',0,'items',{json_sql(checklist)})),200);

    -- Future reservations are created and cancelled through the normal business functions.
    SELECT to_jsonb(r) INTO response FROM book_laboratory(lab_a,'teacher',teacher,today+1,540,600,
        '验证整室占用与参与人员',jsonb_build_array(jsonb_build_object('role','teacher','account',
            (SELECT account FROM local_accounts WHERE id=assistant)))) r;
    response := pg_temp.expect_response(response,201);
    INSERT INTO seed_scenarios VALUES('明日整室预约',(response->>'reservation_id')::BIGINT,'明日 09:00—10:00 占用整室及室内设备；可取消释放。');
    SELECT to_jsonb(r) INTO response FROM book_equipment(eq_a,'teacher',teacher,today+1,600,660) r;
    response := pg_temp.expect_response(response,201);
    INSERT INTO seed_scenarios VALUES('明日设备预约',(response->>'reservation_id')::BIGINT,'明日 10:00—11:00 仅占用示波器，同时阻止整室预约。');
    SELECT to_jsonb(r) INTO response FROM book_equipment(eq_a,'teacher',teacher,today+1,660,720) r;
    response := pg_temp.expect_response(response,201); booking := (response->>'reservation_id')::BIGINT;
    SELECT to_jsonb(r) INTO response FROM cancel_reservation(booking,'teacher',teacher,'演示取消预约并释放时段') r;
    PERFORM pg_temp.expect_response(response,200);
    INSERT INTO seed_scenarios VALUES('已取消预约',booking,'明日 11:00—12:00 已释放；保留本人取消原因及时间。');

    -- Today's full-day fixtures allow interactive arrival and end-check verification.
    INSERT INTO reservations(equipment_id,local_account_id,booking_date,start_minute,end_minute)
    VALUES(eq_a,teacher,today,0,1440) RETURNING id INTO booking;
    INSERT INTO seed_scenarios VALUES('今日待开始',booking,'导入当天可登记开始使用；已到开始时间，不能取消。');
    INSERT INTO reservations(equipment_id,local_account_id,booking_date,start_minute,end_minute)
    VALUES(eq_b,teacher,today,0,1440) RETURNING id INTO booking;
    PERFORM pg_temp.expect_response(start_reservation_usage(booking,'teacher',teacher,
        jsonb_build_object('participants','[]'::jsonb,'operators',jsonb_build_array(
            jsonb_build_object('equipment_id',eq_b::TEXT,'role','teacher','id',teacher::TEXT)))),201);
    INSERT INTO seed_scenarios VALUES('今日使用中',booking,'教师可填写结束检查、上传照片并提交；不能重复登记使用。');

    -- Historical starts are fixtures; end-check and review transitions use production functions.
    FOR i IN 1..7 LOOP
        owner_id := CASE WHEN i=7 THEN promoted ELSE teacher END;
        SELECT jsonb_build_object('role','teacher','id',id::TEXT,'account',account,'name',name)
        INTO owner FROM local_accounts WHERE id=owner_id;
        INSERT INTO reservations(equipment_id,local_account_id,booking_date,start_minute,end_minute)
        VALUES(eq_a,owner_id,today-i,540,600) RETURNING id INTO booking;
        INSERT INTO usage_records(reservation_id,started_at,recorded_at,recorded_by,participants,operators)
        VALUES(booking,(today-i+interval '9 hours 5 minutes') AT TIME ZONE 'Asia/Shanghai',
            (today-i+interval '9 hours 5 minutes') AT TIME ZONE 'Asia/Shanghai',owner,jsonb_build_array(owner),
            jsonb_build_array(owner||jsonb_build_object('equipment_id',eq_a::TEXT,
                'equipment_code',prefix||'-EQ-01','equipment_name','验证·数字示波器')));
        response := pg_temp.expect_response(usage_handover(booking,'teacher',owner_id,'attachment',
            jsonb_build_object('name','验证占位图.png','content_type','image/png','data_base64',{sql_literal(photo)})),201);
        photo_id := response->'attachment'->>'id';
        payload := jsonb_build_object('checklist_revision',1,
            'ended_at',to_char(today-i+interval '9 hours 55 minutes','YYYY-MM-DD HH24:MI:SS'),
            'equipment_condition','设备运行正常，附件齐全。','environment_restoration','台面已清理，物品已归位。',
            'anomalies',CASE WHEN i IN(2,3,4,6) THEN '标签或耗材摆放待管理员核查。' ELSE '无' END,
            'item_handover','钥匙归还实验室。','attachment_ids',jsonb_build_array(photo_id),
            'checks',jsonb_build_array(jsonb_build_object('id','power','value',i<>1,'attachment_ids','[]'::jsonb),
                jsonb_build_object('id','bench','value','台面已清理；附演示占位图。','attachment_ids',jsonb_build_array(photo_id)),
                jsonb_build_object('id','keys','value','已归还','attachment_ids','[]'::jsonb)));
        response := next_usage_reservation(booking);
        IF response IS NOT NULL THEN
            payload := payload||jsonb_build_object('next_reservation_id',response->'reservation_id','next_starts_at',response->'starts_at');
        END IF;
        PERFORM pg_temp.expect_response(usage_handover(booking,'teacher',owner_id,'submit',payload),200);
        IF response IS NOT NULL THEN
            PERFORM pg_temp.expect_response(receive_usage_handover((response->>'reservation_id')::BIGINT,
                response->'recipient'->>'role',(response->'recipient'->>'id')::BIGINT,booking),200);
        END IF;
        IF i IN(2,3,4,6) THEN
            payload := jsonb_build_array(jsonb_build_object('description','补齐设备标签并核对编号。',
                'assignee',jsonb_build_object('role','teacher','id',teacher::TEXT)));
            IF i IN(3,6) THEN
                payload := payload||jsonb_build_array(jsonb_build_object('description','整理耗材并补充清点记录。',
                    'assignee',jsonb_build_object('role','teacher','id',assistant::TEXT)));
            END IF;
            PERFORM pg_temp.expect_response(review_usage(booking,lab_a,'administrator',admin,'rectify',
                jsonb_build_object('revision',0,'opinion','请处理列出的问题后提交整改结果。','issues',payload)),200);
            SELECT r.id::TEXT INTO issue_id FROM usage_rectifications r JOIN usage_records u ON u.id=r.usage_id
            WHERE u.reservation_id=booking ORDER BY r.id LIMIT 1;
            IF i IN(3,4,6) THEN
                PERFORM pg_temp.expect_response(review_usage(booking,NULL,'teacher',teacher,'result',
                    jsonb_build_object('revision',1,'rectification_id',issue_id,'result','已补贴设备标签并核对编号。')),200);
            END IF;
            IF i=4 THEN
                PERFORM pg_temp.expect_response(review_usage(booking,lab_a,'administrator',admin,'recheck',
                    jsonb_build_object('revision',2,'rectification_id',issue_id,'decision','fail','opinion','标签缺少校准日期，请补充。')),200);
                PERFORM pg_temp.expect_response(review_usage(booking,NULL,'teacher',teacher,'result',
                    jsonb_build_object('revision',3,'rectification_id',issue_id,'result','已补充校准日期并再次核对。')),200);
            ELSIF i=6 THEN
                PERFORM pg_temp.expect_response(review_usage(booking,lab_a,'administrator',admin,'recheck',
                    jsonb_build_object('revision',2,'rectification_id',issue_id,'decision','pass','opinion','设备标签核对一致。')),200);
                SELECT r.id::TEXT INTO issue_id FROM usage_rectifications r JOIN usage_records u ON u.id=r.usage_id
                WHERE u.reservation_id=booking ORDER BY r.id DESC LIMIT 1;
                PERFORM pg_temp.expect_response(review_usage(booking,NULL,'teacher',assistant,'result',
                    jsonb_build_object('revision',3,'rectification_id',issue_id,'result','耗材已整理，清点数量一致。')),200);
                PERFORM pg_temp.expect_response(review_usage(booking,lab_a,'administrator',admin,'recheck',
                    jsonb_build_object('revision',4,'rectification_id',issue_id,'decision','pass','opinion','全部问题已解决，同意完成交接。')),200);
            END IF;
        ELSIF i=5 THEN
            PERFORM pg_temp.expect_response(review_usage(booking,lab_a,'administrator',admin,'accept',
                jsonb_build_object('revision',0,'opinion','设备和环境检查符合要求，验收通过。')),200);
        END IF;
        INSERT INTO seed_scenarios VALUES(labels[i],booking,expectations[i]);
    END LOOP;
    UPDATE local_accounts SET role='administrator' WHERE id=promoted;

    -- Check the deliberately different permission scenarios without changing their state.
    SELECT to_jsonb(r) INTO response FROM book_equipment(eq_a,'teacher',visitor,today+2,540,600) r;
    PERFORM pg_temp.expect_response(response,403);
    SELECT to_jsonb(r) INTO response FROM book_equipment((SELECT id FROM equipment WHERE code=prefix||'-EQ-03'),
        'teacher',assistant,today+2,540,600) r;
    PERFORM pg_temp.expect_response(response,403);
    SELECT to_jsonb(r) INTO response FROM book_equipment(eq_a,'teacher',teacher,today+1,540,570) r;
    PERFORM pg_temp.expect_response(response,409);
    PERFORM pg_temp.expect_response(review_usage(booking,lab_a,'administrator',promoted,'accept',
        jsonb_build_object('revision',0,'opinion','自行验收应被拒绝。')),403);

    SELECT to_jsonb(r) INTO response FROM book_equipment(device_target,'teacher',teacher,today+1,720,780) r;
    response := pg_temp.expect_response(response,201);
    booking := (response->>'reservation_id')::BIGINT;
    INSERT INTO seed_scenarios VALUES('待核实设备的预约',booking,'B 室示波器仍可预约。确认停用后，此预约应取消并出现站内通知。');
    response := pg_temp.expect_response(manage_fault(NULL,NULL,'administrator',admin,'create',
        jsonb_build_object('resource_type','equipment','resource_id',device_target::TEXT,
            'reservation_id',booking::TEXT,'description','示波器开机后显示间歇性闪烁，需核实。')),201);
    device_fault := (response->'fault'->>'id')::BIGINT;
    response := pg_temp.expect_response(manage_fault(device_fault,lab_b,'administrator',admin,'impact','{{}}'),200);
    IF response->'impact'->'cancel_reservation_ids' <> jsonb_build_array(booking::TEXT) THEN
        RAISE EXCEPTION '演示设备待取消预约与预期不符';
    END IF;
    INSERT INTO seed_faults VALUES('设备故障待核实',device_fault,'可先预览停用影响，再确认停用、登记维修和复查。');

    SELECT to_jsonb(r) INTO response FROM book_laboratory(lab_c,'teacher',teacher,today+1,780,840,'验证关闭影响','[]') r;
    response := pg_temp.expect_response(response,201);
    future_room := (response->>'reservation_id')::BIGINT;
    SELECT to_jsonb(r) INTO response FROM book_equipment(closure_device,'teacher',teacher,today+1,840,900) r;
    response := pg_temp.expect_response(response,201);
    future_device := (response->>'reservation_id')::BIGINT;

    -- Model an already-started, overdue session so the demo works at any time of day.
    INSERT INTO reservations(equipment_id,local_account_id,booking_date,start_minute,end_minute)
    VALUES(closure_device,teacher,today-1,540,600) RETURNING id INTO retained_booking;
    owner := usage_review_person('teacher',teacher,lab_c);
    INSERT INTO usage_records(reservation_id,started_at,recorded_at,recorded_by,participants,operators)
    VALUES(retained_booking,today-1+interval '9 hours 5 minutes',today-1+interval '9 hours 5 minutes',
        owner,jsonb_build_array(owner),jsonb_build_array(owner||jsonb_build_object('equipment_id',closure_device::TEXT,
            'equipment_code',prefix||'-EQ-06','equipment_name','验证·激光器')));
    response := pg_temp.expect_response(manage_fault(NULL,NULL,'teacher',teacher,'create',
        jsonb_build_object('resource_type','laboratory','resource_id',lab_c::TEXT,
            'reservation_id',retained_booking::TEXT,'description','C 室排风系统异常，现场已停止操作。')),201);
    closure_fault := (response->'fault'->>'id')::BIGINT;
    response := pg_temp.expect_response(manage_fault(closure_fault,lab_c,'administrator',admin,'impact','{{}}'),200);
    impact := response->'impact';
    IF impact->'cancel_reservation_ids' <> jsonb_build_array(future_room::TEXT,future_device::TEXT) OR
       impact->'retain_reservation_ids' <> jsonb_build_array(retained_booking::TEXT) THEN
        RAISE EXCEPTION '演示实验室关闭的取消或保留清单与预期不符';
    END IF;
    response := pg_temp.expect_response(manage_fault(closure_fault,lab_c,'administrator',admin,'verify',
        jsonb_build_object('revision',response->'revision','decision','disable','opinion','核实排风异常，关闭 C 室。',
            'resource_status',response->'resource_status','cancel_reservation_ids',impact->'cancel_reservation_ids',
            'retain_reservation_ids',impact->'retain_reservation_ids')),200);
    PERFORM pg_temp.expect_response(manage_fault(closure_fault,lab_c,'administrator',admin,'handling',
        jsonb_build_object('revision',response->'fault'->'revision','reservation_id',retained_booking::TEXT,
            'note','已联系使用负责人，完成现场断电，待提交结束检查。')),200);
    INSERT INTO seed_scenarios VALUES
        ('关闭后取消的整室预约',future_room,'我的预约显示系统取消、故障原因和时间。'),
        ('关闭后取消的设备预约',future_device,'设备自身状态正常，所属实验室关闭。原预约显示系统取消。'),
        ('关闭后保留的使用',retained_booking,'教师可查看故障和现场处置说明，并提交结束检查，随后管理员可验收。');
    INSERT INTO seed_faults VALUES('实验室关闭与交接',closure_fault,'已取消两项未开始预约并保留一项已开始使用。可核对处置、交接和恢复。');
END; $seed$;
SELECT jsonb_build_object('batch',{sql_literal(batch)},
    'labs',(SELECT jsonb_agg(jsonb_build_object('id',id::TEXT,'code',code,'name',name) ORDER BY code)
        FROM laboratories WHERE code LIKE {sql_literal(batch + '-LAB-%')}),
    'accounts',(SELECT jsonb_agg(jsonb_build_object('id',id::TEXT,'account',account,'role',role) ORDER BY id)
        FROM local_accounts WHERE account LIKE {sql_literal(batch.lower() + '-%')}),
    'scenarios',(SELECT jsonb_agg(jsonb_build_object('label',s.label,'reservation_id',b.id::TEXT,
        'date',b.booking_date,'booking_status',b.status,'usage_status',u.status,'expectation',s.expectation) ORDER BY b.id)
        FROM seed_scenarios s JOIN reservations b ON b.id=s.reservation_id LEFT JOIN usage_records u ON u.reservation_id=b.id),
    'faults',(SELECT jsonb_agg(jsonb_build_object('id',f.id::TEXT,'label',s.label,'status',f.status,
        'laboratory_code',l.code,'resource_code',COALESCE(e.code,l.code),'expectation',s.expectation) ORDER BY f.id)
        FROM seed_faults s JOIN resource_faults f ON f.id=s.fault_id JOIN laboratories l ON l.id=f.laboratory_id
        LEFT JOIN equipment e ON e.id=f.equipment_id));
COMMIT;
"""


def report_text(batch, accounts, manifest=None):
    lines = [f'# 功能验证数据：{batch}', '',
             '使用本机项目数据库。登录页面选择“教师与管理员”。所有新增资料均为虚构演示数据。', '',
             '| 用途 | 账号 | 密码 |', '| --- | --- | --- |']
    for account in accounts.values():
        lines.append(f"| {account['name']} | {account['account']} | {account['password']} |")
    lines += ['', '教师有 A、B、C 实验室准入和分析仪器类别资格。协作教师有 A、B 实验室准入，无分析仪器资格。',
              '访客教师：无实验室准入；管理员：管理本批次全部实验室；晋升管理员：仅管理 A 实验室。', '']
    if manifest:
        lines += ['| 实验室编号 | 名称 |', '| --- | --- |']
        lines += [f"| {lab['code']} | {lab['name']} |" for lab in manifest['labs']]
        lines += ['', '| 预约编号 | 场景 | 日期 | 当前状态 | 预期行为 |', '| --- | --- | --- | --- | --- |']
        for scenario in manifest['scenarios']:
            state = scenario['usage_status'] or scenario['booking_status']
            lines.append(f"| #{scenario['reservation_id']} | {scenario['label']} | {scenario['date']} | {state} | {scenario['expectation']} |")
        lines += ['', '| 故障编号 | 场景 | 实验室 | 资源编号 | 当前状态 | 预期行为 |',
                  '| --- | --- | --- | --- | --- | --- |']
        for fault in manifest['faults']:
            status = {'reported': '待核实', 'confirmed': '已确认'}[fault['status']]
            lines.append(f"| #{fault['id']} | {fault['label']} | {fault['laboratory_code']} | {fault['resource_code']} | {status} | {fault['expectation']} |")
        lines += ['', '## 操作路径', '',
                  '- 教师：我的预约 → 详情 → 到场与开始使用／结束检查与交接／验收与整改进展。',
                  '- 管理员：实验室 → 验证·基础物理实验室 → 验收与整改。',
                  '- 整改责任人：我的整改 → 提交处理结果。',
                  '- B 室故障：管理员在「实验室 → 故障与停用」打开待核实的示波器故障。预览时核对待取消预约，确认停用后，用教师账号查看系统通知。登记维修结果并复查通过后，示波器可重新预约。',
                  '- C 室关闭：用教师账号在「我的预约」核对两项系统取消，打开保留的使用查看处置说明并提交结束检查。切换管理员，在「验收与整改」通过验收，再到「运行历史」核对故障和交接。',
                  '- C 室恢复：管理员在故障详情登记排风维修结果并复查通过。资源页面应恢复可预约，原取消预约和通知仍可查看。',
                  '- 资源查询：两间实验室有同名示波器；B 室有需资格的扫描电镜和停用天平。',
                  '- 协作教师预约扫描电镜应因缺少资格被拒绝；访客教师预约 A、B 室设备应因缺少准入被拒绝。',
                  '- 未来 30 天全天开放，留有空闲时段可新建预约；明日已有整室和设备占用，可核对相邻时段。', '',
                  '今日待开始场景仅在导入当天可登记使用；之后可重新运行脚本建立新批次。',
                  '照片是用于验证附件显示的 1×1 像素占位图，不是实验现场照片。',
                  '历史开始记录由脚本预置。交接、验收、整改、故障核实和关闭通过项目现有业务函数生成。',
                  '这批数据不修改已有学生的权限；学生校园认证仍使用真实校园账号。', '',
                  '完整机器可读清单保存在同目录的同名 JSON 文件中。']
    return '\n'.join(lines) + '\n'


def main():
    connection = os.environ.get('LAB_DATABASE_URL')
    if not connection:
        raise SystemExit('请先加载 EXP/.env，设置 LAB_DATABASE_URL。')
    batch = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('VERIFY-%Y%m%d-%H%M%S')
    names = dict(teacher='演示教师', assistant='演示协作教师', visitor='演示访客教师',
                 admin='演示管理员', promoted='演示晋升管理员')
    accounts = {key: dict(account=f'{batch.lower()}-{key}', name=name, password=secrets.token_urlsafe(15))
                for key, name in names.items()}
    output_dir = ROOT / '.verification'
    output_dir.mkdir(mode=0o700, exist_ok=True)
    report = output_dir / f'{batch}.md'
    with open(report, 'x', encoding='utf-8', opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
        file.write(report_text(batch, accounts))
    result = subprocess.run(['psql', connection, '-XwqAt', '-v', 'ON_ERROR_STOP=1'],
                            input=seed_sql(batch, accounts), text=True, capture_output=True)
    if result.returncode:
        report.unlink()
        raise SystemExit('导入失败，数据库事务已回滚：\n' + result.stderr)
    manifest = json.loads(result.stdout)
    report.write_text(report_text(batch, accounts, manifest), encoding='utf-8')
    manifest_path = report.with_suffix('.json')
    with open(manifest_path, 'x', encoding='utf-8', opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)
    print(f'已添加 3 间实验室、6 台设备、5 个账号、{len(manifest["scenarios"])} 个预约场景和 {len(manifest["faults"])} 项故障。')
    print(f'账号密码与验证步骤：{report}')
    print('已有资料未覆盖；再次执行将添加独立的新批次。')


if __name__ == '__main__':
    main()
