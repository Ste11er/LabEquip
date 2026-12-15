CREATE TABLE IF NOT EXISTS students (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campus_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ
);

ALTER TABLE students ALTER COLUMN last_login_at DROP NOT NULL, ALTER COLUMN last_login_at DROP DEFAULT;

CREATE TABLE IF NOT EXISTS local_accounts (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account TEXT NOT NULL UNIQUE CHECK (account <> ''),
    name TEXT NOT NULL CHECK (name <> ''),
    role TEXT NOT NULL CHECK (role IN ('teacher', 'administrator')),
    password_salt TEXT NOT NULL CHECK (password_salt ~ '^[0-9a-f]{32}$'),
    password_hash TEXT NOT NULL CHECK (password_hash ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ
);

ALTER TABLE local_accounts ADD COLUMN IF NOT EXISTS platform_admin BOOLEAN NOT NULL DEFAULT false
    CHECK (NOT platform_admin OR role='administrator');

CREATE TABLE IF NOT EXISTS laboratories (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

ALTER TABLE laboratories
    ADD COLUMN IF NOT EXISTS location TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS purpose TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'disabled'));

CREATE TABLE IF NOT EXISTS equipment (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (code <> ''),
    name TEXT NOT NULL CHECK (name <> ''),
    laboratory_id BIGINT NOT NULL REFERENCES laboratories(id),
    purpose TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled'))
);

CREATE TABLE IF NOT EXISTS administrator_labs (
    account_id BIGINT NOT NULL REFERENCES local_accounts(id),
    lab_id BIGINT NOT NULL REFERENCES laboratories(id),
    PRIMARY KEY (account_id, lab_id)
);

CREATE OR REPLACE FUNCTION can_manage_lab(p_actor BIGINT,p_lab BIGINT)
RETURNS BOOLEAN LANGUAGE sql STABLE AS $$
    SELECT EXISTS(
        SELECT 1 FROM local_accounts a WHERE a.id=p_actor AND a.role='administrator'
          AND ((a.platform_admin AND EXISTS(SELECT 1 FROM laboratories WHERE id=p_lab)) OR EXISTS(
              SELECT 1 FROM administrator_labs m WHERE m.account_id=a.id AND m.lab_id=p_lab))
    );
$$;

ALTER TABLE laboratories
    ADD COLUMN IF NOT EXISTS access_requirement TEXT NOT NULL
        DEFAULT '须具备本实验室准入权限';

ALTER TABLE equipment
    ADD COLUMN IF NOT EXISTS qualification_requirement TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS laboratory_openings (
    laboratory_id BIGINT NOT NULL REFERENCES laboratories(id),
    opening_date DATE NOT NULL,
    start_minute SMALLINT NOT NULL CHECK (start_minute >= 0 AND start_minute % 30 = 0),
    end_minute SMALLINT NOT NULL CHECK (end_minute <= 1440 AND end_minute % 30 = 0),
    CHECK (start_minute < end_minute),
    PRIMARY KEY (laboratory_id, opening_date, start_minute, end_minute)
);

CREATE TABLE IF NOT EXISTS equipment_openings (
    equipment_id BIGINT NOT NULL REFERENCES equipment(id),
    opening_date DATE NOT NULL,
    start_minute SMALLINT NOT NULL CHECK (start_minute >= 0 AND start_minute % 30 = 0),
    end_minute SMALLINT NOT NULL CHECK (end_minute <= 1440 AND end_minute % 30 = 0),
    CHECK (start_minute < end_minute),
    PRIMARY KEY (equipment_id, opening_date, start_minute, end_minute)
);

CREATE TABLE IF NOT EXISTS reservations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    laboratory_id BIGINT REFERENCES laboratories(id),
    equipment_id BIGINT REFERENCES equipment(id),
    student_id BIGINT REFERENCES students(id),
    local_account_id BIGINT REFERENCES local_accounts(id),
    booking_date DATE NOT NULL,
    start_minute SMALLINT NOT NULL CHECK (start_minute >= 0 AND start_minute % 30 = 0),
    end_minute SMALLINT NOT NULL CHECK (end_minute <= 1440 AND end_minute % 30 = 0),
    status TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'cancelled')),
    CHECK (start_minute < end_minute),
    CHECK (num_nonnulls(laboratory_id, equipment_id) = 1),
    CHECK (num_nonnulls(student_id, local_account_id) = 1)
);

ALTER TABLE reservations
    ADD COLUMN IF NOT EXISTS cancellation_source TEXT
        CHECK (cancellation_source IN ('user', 'administrator', 'system')),
    ADD COLUMN IF NOT EXISTS cancellation_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cancelled_by JSONB;

CREATE TABLE IF NOT EXISTS usage_records (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id BIGINT NOT NULL UNIQUE REFERENCES reservations(id),
    started_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION guard_usage_reservation() RETURNS trigger
LANGUAGE plpgsql VOLATILE AS $$
BEGIN
    PERFORM id FROM reservations WHERE id=NEW.reservation_id AND status='confirmed' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='已取消或不存在的预约不能登记使用。';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER usage_reservation_guard
BEFORE INSERT OR UPDATE OF reservation_id ON usage_records
FOR EACH ROW EXECUTE FUNCTION guard_usage_reservation();

CREATE TABLE IF NOT EXISTS equipment_categories (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

ALTER TABLE equipment ADD COLUMN IF NOT EXISTS category_id BIGINT REFERENCES equipment_categories(id);

CREATE TABLE IF NOT EXISTS laboratory_admissions (
    laboratory_id BIGINT NOT NULL REFERENCES laboratories(id),
    student_id BIGINT REFERENCES students(id),
    local_account_id BIGINT REFERENCES local_accounts(id),
    CHECK (num_nonnulls(student_id, local_account_id) = 1),
    UNIQUE NULLS NOT DISTINCT (laboratory_id, student_id, local_account_id)
);

CREATE TABLE IF NOT EXISTS equipment_qualifications (
    equipment_id BIGINT REFERENCES equipment(id),
    category_id BIGINT REFERENCES equipment_categories(id),
    student_id BIGINT REFERENCES students(id),
    local_account_id BIGINT REFERENCES local_accounts(id),
    CHECK (num_nonnulls(equipment_id, category_id) = 1),
    CHECK (num_nonnulls(student_id, local_account_id) = 1)
);

ALTER TABLE equipment_qualifications
    ADD COLUMN IF NOT EXISTS laboratory_id BIGINT REFERENCES laboratories(id),
    DROP CONSTRAINT IF EXISTS equipment_qualifications_equipment_id_category_id_student_i_key;

CREATE UNIQUE INDEX IF NOT EXISTS equipment_qualifications_scope_key
    ON equipment_qualifications(equipment_id,category_id,student_id,local_account_id,laboratory_id)
    NULLS NOT DISTINCT;

WITH legacy AS (
    DELETE FROM equipment_qualifications WHERE category_id IS NOT NULL AND laboratory_id IS NULL
    RETURNING category_id,student_id,local_account_id
)
INSERT INTO equipment_qualifications(category_id,student_id,local_account_id,laboratory_id)
SELECT DISTINCT q.category_id,q.student_id,q.local_account_id,e.laboratory_id
FROM legacy q JOIN equipment e ON e.category_id=q.category_id
ON CONFLICT DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conrelid='equipment_qualifications'::regclass
                  AND conname='equipment_qualifications_category_scope_check') THEN
        ALTER TABLE equipment_qualifications ADD CONSTRAINT equipment_qualifications_category_scope_check
            CHECK ((category_id IS NULL)=(laboratory_id IS NULL));
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION has_equipment_qualification(device equipment,p_student BIGINT,p_teacher BIGINT)
RETURNS BOOLEAN LANGUAGE sql STABLE AS $$
    SELECT btrim(device.qualification_requirement)='' OR EXISTS(
        SELECT 1 FROM equipment_qualifications q
        WHERE (q.student_id=p_student OR q.local_account_id=p_teacher)
          AND (q.equipment_id=device.id OR
               (q.category_id=device.category_id AND q.laboratory_id=device.laboratory_id))
    );
$$;

CREATE OR REPLACE FUNCTION student_bookable_resources(p_student BIGINT)
RETURNS TABLE(resource_type TEXT,resource_id BIGINT,lab_id BIGINT)
LANGUAGE sql STABLE AS $$
    WITH admitted_labs AS (
        SELECT l.id FROM laboratories l JOIN laboratory_admissions a ON a.laboratory_id=l.id
        WHERE a.student_id=p_student AND l.status='active'
    )
    SELECT 'laboratory',l.id,l.id
    FROM admitted_labs l
    WHERE NOT EXISTS(SELECT 1 FROM equipment e WHERE e.laboratory_id=l.id AND e.status<>'active')
    UNION ALL
    SELECT 'equipment',e.id,e.laboratory_id
    FROM equipment e JOIN admitted_labs l ON l.id=e.laboratory_id
    WHERE e.status='active' AND has_equipment_qualification(e,p_student,NULL);
$$;

CREATE OR REPLACE FUNCTION prevent_reservation_overlap() RETURNS trigger
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
BEGIN
    IF NEW.status <> 'confirmed' THEN
        IF EXISTS (SELECT 1 FROM usage_records WHERE reservation_id=NEW.id) THEN
            RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='已登记使用的预约不能取消。';
        END IF;
        RETURN NEW;
    END IF;
    target_lab := NEW.laboratory_id;
    IF target_lab IS NULL THEN
        SELECT laboratory_id INTO target_lab FROM equipment WHERE id=NEW.equipment_id;
    END IF;
    -- All room and equipment writers serialize on the same laboratory row.
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    IF EXISTS (
        SELECT 1 FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
        WHERE b.id<>NEW.id AND b.status='confirmed' AND b.booking_date=NEW.booking_date
              AND b.start_minute<NEW.end_minute AND b.end_minute>NEW.start_minute
              AND ((NEW.laboratory_id IS NOT NULL AND
                    (b.laboratory_id=target_lab OR e.laboratory_id=target_lab))
                   OR (NEW.equipment_id IS NOT NULL AND
                       (b.laboratory_id=target_lab OR b.equipment_id=NEW.equipment_id)))
    ) THEN
        RAISE EXCEPTION USING ERRCODE='23P01', MESSAGE='预约时段已被占用，请刷新后重新选择。';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER reservation_overlap_guard
BEFORE INSERT OR UPDATE ON reservations
FOR EACH ROW EXECUTE FUNCTION prevent_reservation_overlap();

CREATE OR REPLACE FUNCTION check_reservation_owner_slot(
    p_role TEXT, p_user BIGINT, p_date DATE, p_start INTEGER, p_end INTEGER, p_ignore BIGINT
) RETURNS VOID LANGUAGE plpgsql VOLATILE AS $$
BEGIN
    -- The caller holds the target lab lock. The owner lock also serializes bookings across labs.
    PERFORM pg_advisory_xact_lock(CASE WHEN p_role='student' THEN p_user ELSE -p_user END);
    IF EXISTS (
        SELECT 1 FROM reservations b
        WHERE b.status='confirmed' AND b.booking_date=p_date AND b.id IS DISTINCT FROM p_ignore
          AND b.start_minute<p_end AND b.end_minute>p_start
          AND ((p_role='student' AND b.student_id=p_user) OR (p_role='teacher' AND b.local_account_id=p_user))
    ) THEN
        RAISE EXCEPTION USING ERRCODE='23P01', MESSAGE='该时段与您已有的预约重叠，请重新选择。';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION book_equipment(
    p_equipment BIGINT, p_role TEXT, p_user BIGINT,
    p_date DATE, p_start INTEGER, p_end INTEGER, p_reservation BIGINT
) RETURNS TABLE(http_status INTEGER, message TEXT, reservation_id BIGINT)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
    lab_state TEXT;
    device equipment%ROWTYPE;
    created_id BIGINT;
BEGIN
    IF p_date IS NULL OR p_start IS NULL OR p_end IS NULL OR
       p_start<0 OR p_end>1440 OR p_start>=p_end OR p_start%30<>0 OR p_end%30<>0 THEN
        RETURN QUERY SELECT 400, '请选择同一天内有效的 30 分钟整倍数时段。', NULL::BIGINT;
        RETURN;
    END IF;
    SELECT laboratory_id INTO target_lab FROM equipment WHERE id=p_equipment;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 404, '未找到该设备。', NULL::BIGINT; RETURN;
    END IF;
    SELECT status INTO lab_state FROM laboratories WHERE id=target_lab FOR UPDATE;
    SELECT * INTO device FROM equipment WHERE id=p_equipment FOR UPDATE;
    IF lab_state<>'active' OR device.status<>'active' THEN
        RETURN QUERY SELECT 409, '实验室已关闭或设备已停用。', NULL::BIGINT; RETURN;
    END IF;
    IF p_role='student' THEN
        PERFORM id FROM students WHERE id=p_user FOR SHARE;
    ELSIF p_role='teacher' THEN
        PERFORM id FROM local_accounts WHERE id=p_user AND role='teacher' FOR SHARE;
    ELSE
        RETURN QUERY SELECT 403, '仅学生和教师可以预约设备。', NULL::BIGINT; RETURN;
    END IF;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 403, '当前身份已失效，请重新登录。', NULL::BIGINT; RETURN;
    END IF;
    PERFORM 1 FROM laboratory_admissions a
    WHERE a.laboratory_id=target_lab AND
          ((p_role='student' AND a.student_id=p_user) OR
           (p_role='teacher' AND a.local_account_id=p_user)) FOR SHARE;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 403, '尚未获得该实验室准入权限。', NULL::BIGINT; RETURN;
    END IF;
    IF NOT has_equipment_qualification(device,CASE WHEN p_role='student' THEN p_user END,
                                              CASE WHEN p_role='teacher' THEN p_user END) THEN
        RETURN QUERY SELECT 403, '尚未获得该设备或所属类别的使用资格。', NULL::BIGINT; RETURN;
    END IF;
    IF (p_date+p_start*interval '1 minute') AT TIME ZONE 'Asia/Shanghai' <= clock_timestamp() THEN
        RETURN QUERY SELECT 400, '预约开始时间必须在未来。', NULL::BIGINT; RETURN;
    END IF;
    IF EXISTS (
        SELECT 1 FROM generate_series(p_start,p_end-30,30) AS minute
        WHERE NOT EXISTS (
            SELECT 1 FROM laboratory_openings o WHERE o.laboratory_id=target_lab
            AND o.opening_date=p_date AND o.start_minute<=minute AND o.end_minute>=minute+30
        ) OR NOT EXISTS (
            SELECT 1 FROM equipment_openings o WHERE o.equipment_id=p_equipment
            AND o.opening_date=p_date AND o.start_minute<=minute AND o.end_minute>=minute+30
        )
    ) THEN
        RETURN QUERY SELECT 409, '预约区间未完整落在实验室及设备开放时段内。', NULL::BIGINT; RETURN;
    END IF;
    PERFORM check_reservation_owner_slot(p_role,p_user,p_date,p_start,p_end,p_reservation);
    IF p_reservation IS NOT NULL THEN
        UPDATE reservations SET booking_date=p_date,start_minute=p_start,end_minute=p_end
        WHERE id=p_reservation;
        RETURN QUERY SELECT 200, '预约时间已更新。', p_reservation; RETURN;
    END IF;
    INSERT INTO reservations(equipment_id,student_id,local_account_id,booking_date,start_minute,end_minute)
    VALUES (p_equipment, CASE WHEN p_role='student' THEN p_user END,
            CASE WHEN p_role='teacher' THEN p_user END, p_date,p_start,p_end)
    RETURNING id INTO created_id;
    RETURN QUERY SELECT 201, '预约已确认。', created_id;
EXCEPTION WHEN exclusion_violation THEN
    RETURN QUERY SELECT 409, SQLERRM, NULL::BIGINT;
END;
$$;

CREATE OR REPLACE FUNCTION book_equipment(
    p_equipment BIGINT, p_role TEXT, p_user BIGINT, p_date DATE, p_start INTEGER, p_end INTEGER
) RETURNS TABLE(http_status INTEGER, message TEXT, reservation_id BIGINT)
LANGUAGE sql VOLATILE AS $$
    SELECT * FROM book_equipment(p_equipment,p_role,p_user,p_date,p_start,p_end,NULL);
$$;

CREATE OR REPLACE FUNCTION cancel_reservation(
    p_reservation BIGINT, p_role TEXT, p_user BIGINT, p_reason TEXT, p_lab BIGINT
) RETURNS TABLE(http_status INTEGER, message TEXT)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
    booking reservations%ROWTYPE;
    actor JSONB;
BEGIN
    IF p_role='administrator' AND p_lab IS NOT NULL THEN
        target_lab := p_lab;
    ELSE
        SELECT COALESCE(b.laboratory_id,e.laboratory_id) INTO target_lab
        FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
        WHERE b.id=p_reservation AND ((p_role='student' AND b.student_id=p_user) OR
              (p_role='teacher' AND b.local_account_id=p_user));
        IF NOT FOUND THEN
            RETURN QUERY SELECT 404, '未找到本人的该预约记录。'; RETURN;
        END IF;
    END IF;
    -- Follow the same lock order as booking, then lock the individual reservation.
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    IF p_role='student' THEN
        PERFORM id FROM students WHERE id=p_user FOR SHARE;
    ELSIF p_role='teacher' THEN
        PERFORM id FROM local_accounts WHERE id=p_user AND role='teacher' FOR SHARE;
    ELSIF p_role='administrator' THEN
        SELECT jsonb_build_object('role',a.role,'id',a.id::TEXT,'name',a.name,'account',a.account) INTO actor
        FROM local_accounts a WHERE a.id=p_user AND can_manage_lab(p_user,target_lab) FOR SHARE OF a;
        IF NOT FOUND THEN
            RETURN QUERY SELECT 403, '无该实验室管理权限。'; RETURN;
        END IF;
        IF COALESCE(p_reason,'') !~ '[^[:space:]]' OR length(btrim(p_reason))>5000 THEN
            RETURN QUERY SELECT 400, '请填写 1—5000 字符的撤销原因。'; RETURN;
        END IF;
    ELSE
        RETURN QUERY SELECT 403, '仅学生和教师可以取消本人预约。'; RETURN;
    END IF;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 403, '当前身份已失效，请重新登录。'; RETURN;
    END IF;
    SELECT b.* INTO booking FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
    WHERE b.id=p_reservation AND COALESCE(b.laboratory_id,e.laboratory_id)=target_lab AND
          ((p_role='student' AND b.student_id=p_user) OR (p_role='teacher' AND b.local_account_id=p_user)
           OR (p_role='administrator' AND p_lab IS NOT NULL)) FOR UPDATE OF b;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 404, '未找到该预约记录。'; RETURN;
    END IF;
    IF booking.status='cancelled' THEN
        RETURN QUERY SELECT 200, '该预约已取消，无需重复操作。'; RETURN;
    END IF;
    IF (booking.booking_date+booking.start_minute*interval '1 minute')
       AT TIME ZONE 'Asia/Shanghai' <= clock_timestamp() THEN
        RETURN QUERY SELECT 409, '已到预约开始时间，不能取消。'; RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM usage_records WHERE reservation_id=booking.id) THEN
        RETURN QUERY SELECT 409, '已登记使用的预约不能取消。'; RETURN;
    END IF;
    UPDATE reservations SET status='cancelled',
        cancellation_source=CASE WHEN actor IS NULL THEN 'user' ELSE 'administrator' END,
        cancellation_reason=COALESCE(NULLIF(btrim(p_reason),''),'本人取消预约'),
        cancelled_at=clock_timestamp(), cancelled_by=actor WHERE id=booking.id;
    RETURN QUERY SELECT 200, '预约已取消，相关占用已释放。';
END;
$$;

CREATE OR REPLACE FUNCTION cancel_reservation(
    p_reservation BIGINT, p_role TEXT, p_user BIGINT, p_reason TEXT
) RETURNS TABLE(http_status INTEGER, message TEXT)
LANGUAGE sql VOLATILE AS $$
    SELECT * FROM cancel_reservation(p_reservation,p_role,p_user,p_reason,NULL);
$$;

ALTER TABLE laboratories ADD COLUMN IF NOT EXISTS responsible_person TEXT NOT NULL DEFAULT '';
ALTER TABLE equipment
    ADD COLUMN IF NOT EXISTS model TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS purchased_on DATE,
    ADD COLUMN IF NOT EXISTS accepted_on DATE,
    ADD COLUMN IF NOT EXISTS responsible_person TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS resource_archive_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    laboratory_id BIGINT NOT NULL REFERENCES laboratories(id),
    actor_id BIGINT NOT NULL REFERENCES local_accounts(id),
    action TEXT NOT NULL,
    before_data JSONB,
    after_data JSONB NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION equipment_archive_issue(data JSONB)
RETURNS TEXT LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE field TEXT;
BEGIN
    FOREACH field IN ARRAY ARRAY['code','name','model','responsible_person','purpose'] LOOP
        IF jsonb_typeof(data->field) IS DISTINCT FROM 'string' OR btrim(data->>field)='' THEN
            RETURN '请完整填写设备编号、名称、型号、负责人和用途。';
        END IF;
    END LOOP;
    IF jsonb_typeof(data->'qualification_requirement') IS DISTINCT FROM 'string' THEN
        RETURN '设备资格要求须为文字，可留空。';
    END IF;
    IF COALESCE(data->>'purchased_on','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' OR
       COALESCE(data->>'accepted_on','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN
        RETURN '购入日期和验收日期须为 YYYY-MM-DD。';
    END IF;
    IF (data->>'purchased_on')::DATE>(data->>'accepted_on')::DATE THEN
        RETURN '验收日期不能早于购入日期。';
    END IF;
    RETURN NULL;
EXCEPTION WHEN datetime_field_overflow OR invalid_datetime_format THEN
    RETURN '购入日期或验收日期无效。';
END; $$;

CREATE OR REPLACE FUNCTION resource_archives(actor BIGINT, lab BIGINT, operation TEXT, data JSONB)
RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE result JSONB; before_value JSONB; after_value JSONB; target BIGINT; manager JSONB; platform BOOLEAN;
BEGIN
    PERFORM id FROM laboratories WHERE id=lab FOR UPDATE;
    SELECT a.platform_admin INTO platform FROM local_accounts a
    WHERE a.id=actor AND can_manage_lab(actor,lab) FOR SHARE OF a;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
    END IF;
    IF operation='overview' THEN
        SELECT jsonb_build_object(
            'can_assign_managers',platform,
            'laboratory',to_jsonb(l)||jsonb_build_object('id',l.id::TEXT),
            'equipment',COALESCE((SELECT jsonb_agg(to_jsonb(e)||jsonb_build_object('id',e.id::TEXT,'laboratory_id',e.laboratory_id::TEXT) ORDER BY e.code) FROM equipment e WHERE e.laboratory_id=lab),'[]'),
            'managers',COALESCE((SELECT jsonb_agg(account_id::TEXT ORDER BY account_id) FROM administrator_labs WHERE lab_id=lab),'[]'),
            'administrator_options',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',id::TEXT,'name',name,'account',account) ORDER BY account)
                FROM local_accounts a WHERE a.role='administrator' AND NOT a.platform_admin
                    AND (platform OR EXISTS(SELECT 1 FROM administrator_labs WHERE lab_id=lab AND account_id=a.id))),'[]'),
            'history',COALESCE((SELECT jsonb_agg(h ORDER BY h.id::BIGINT DESC) FROM (
                SELECT h.id::TEXT AS id,h.action,h.before_data,h.after_data,
                    to_char(h.recorded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS') AS recorded_at,
                    a.name AS actor_name FROM resource_archive_history h JOIN local_accounts a ON a.id=h.actor_id
                WHERE h.laboratory_id=lab) h),'[]')) INTO result FROM laboratories l WHERE l.id=lab;
        RETURN result||jsonb_build_object('http_status',200);
    ELSIF operation='laboratory' THEN
        IF jsonb_typeof(data->'name') IS DISTINCT FROM 'string' OR btrim(data->>'name')='' OR
           jsonb_typeof(data->'location') IS DISTINCT FROM 'string' OR btrim(data->>'location')='' OR
           jsonb_typeof(data->'purpose') IS DISTINCT FROM 'string' OR btrim(data->>'purpose')='' OR
           jsonb_typeof(data->'responsible_person') IS DISTINCT FROM 'string' OR btrim(data->>'responsible_person')='' THEN
            RAISE check_violation;
        END IF;
        SELECT to_jsonb(l) INTO before_value FROM laboratories l WHERE id=lab;
        UPDATE laboratories SET name=btrim(data->>'name'),location=btrim(data->>'location'),
            purpose=btrim(data->>'purpose'),responsible_person=btrim(data->>'responsible_person')
        WHERE id=lab RETURNING to_jsonb(laboratories) INTO after_value;
    ELSIF operation='equipment' THEN
        IF equipment_archive_issue(data) IS NOT NULL THEN
            RAISE check_violation;
        END IF;
        target:=NULLIF(data->>'id','')::BIGINT;
        IF target IS NOT NULL THEN
            SELECT to_jsonb(e) INTO before_value FROM equipment e WHERE id=target AND laboratory_id=lab FOR UPDATE;
            IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到本实验室设备。'); END IF;
            IF (data->>'qualification_requirement') IS DISTINCT FROM (before_value->>'qualification_requirement') AND
                EXISTS(SELECT 1 FROM reservations WHERE status='confirmed' AND (equipment_id=target OR laboratory_id=lab)
                    AND (booking_date+end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>clock_timestamp()) THEN
                RETURN jsonb_build_object('http_status',409,'message','存在有效预约，暂不能修改设备资格要求。');
            END IF;
            UPDATE equipment SET code=btrim(data->>'code'),name=btrim(data->>'name'),model=btrim(data->>'model'),
                purchased_on=(data->>'purchased_on')::DATE,accepted_on=(data->>'accepted_on')::DATE,
                responsible_person=btrim(data->>'responsible_person'),purpose=btrim(data->>'purpose'),
                qualification_requirement=btrim(data->>'qualification_requirement')
            WHERE id=target RETURNING to_jsonb(equipment) INTO after_value;
        ELSE
            INSERT INTO equipment(code,name,laboratory_id,model,purchased_on,accepted_on,responsible_person,purpose,qualification_requirement)
            VALUES(btrim(data->>'code'),btrim(data->>'name'),lab,btrim(data->>'model'),(data->>'purchased_on')::DATE,
                (data->>'accepted_on')::DATE,btrim(data->>'responsible_person'),btrim(data->>'purpose'),btrim(data->>'qualification_requirement'))
            RETURNING to_jsonb(equipment) INTO after_value;
        END IF;
    ELSIF operation='managers' THEN
        IF NOT platform THEN
            RETURN jsonb_build_object('http_status',403,'message','仅平台管理员可分配实验室管理权限。');
        END IF;
        IF jsonb_typeof(data->'ids') IS DISTINCT FROM 'array' THEN RAISE check_violation; END IF;
        FOR manager IN SELECT value FROM jsonb_array_elements(data->'ids') LOOP
            IF jsonb_typeof(manager) IS DISTINCT FROM 'string' OR NOT EXISTS(
                SELECT 1 FROM local_accounts WHERE id::TEXT=manager#>>'{}' AND role='administrator' AND NOT platform_admin) THEN
                RAISE check_violation;
            END IF;
        END LOOP;
        SELECT COALESCE(jsonb_agg(account_id::TEXT ORDER BY account_id),'[]') INTO before_value FROM administrator_labs WHERE lab_id=lab;
        DELETE FROM administrator_labs WHERE lab_id=lab;
        INSERT INTO administrator_labs SELECT DISTINCT (value#>>'{}')::BIGINT,lab FROM jsonb_array_elements(data->'ids');
        SELECT COALESCE(jsonb_agg(account_id::TEXT ORDER BY account_id),'[]') INTO after_value FROM administrator_labs WHERE lab_id=lab;
    ELSE
        RETURN jsonb_build_object('http_status',400,'message','未知档案操作。');
    END IF;
    INSERT INTO resource_archive_history(laboratory_id,actor_id,action,before_data,after_data)
    VALUES(lab,actor,operation,before_value,after_value);
    RETURN jsonb_build_object('http_status',200,'message','档案已保存。');
EXCEPTION
    WHEN unique_violation THEN RETURN jsonb_build_object('http_status',409,'message','设备编号已存在。');
    WHEN check_violation OR foreign_key_violation OR invalid_text_representation OR datetime_field_overflow OR invalid_datetime_format OR numeric_value_out_of_range THEN
        RETURN jsonb_build_object('http_status',400,'message','请完整填写档案，检查日期、编号及关联人员。');
END; $$;

CREATE OR REPLACE FUNCTION import_equipment_archives(p_actor BIGINT,p_lab BIGINT,p_commit BOOLEAN,p_rows JSONB)
RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE issues JSONB;
BEGIN
    IF p_commit THEN
        PERFORM id FROM laboratories WHERE id=p_lab FOR UPDATE;
    END IF;
    PERFORM a.id FROM local_accounts a
    WHERE a.id=p_actor AND can_manage_lab(p_actor,p_lab) FOR SHARE OF a;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
    END IF;
    IF jsonb_typeof(p_rows) IS DISTINCT FROM 'array' THEN
        RETURN jsonb_build_object('http_status',400,'message','请提交设备行列表。');
    END IF;
    IF jsonb_array_length(p_rows) NOT BETWEEN 1 AND 500 THEN
        RETURN jsonb_build_object('http_status',400,'message','每批可导入 1—500 台设备。');
    END IF;

    WITH numbered AS (
        SELECT data, ordinal, btrim(data->>'code') AS code,
            count(*) OVER (PARTITION BY btrim(data->>'code')) AS code_count
        FROM jsonb_array_elements(p_rows) WITH ORDINALITY AS r(data,ordinal)
    ), checked AS (
        SELECT ordinal, COALESCE(equipment_archive_issue(data), CASE
            WHEN data ? 'id' OR data ? 'laboratory_id' THEN '批量导入只在当前实验室新增设备。'
            WHEN code_count>1 THEN '文件内设备编号重复。'
            WHEN EXISTS(SELECT 1 FROM equipment e WHERE e.code=numbered.code) THEN '设备编号已存在。'
        END) AS message FROM numbered
    )
    SELECT COALESCE(jsonb_agg(jsonb_build_object('index',ordinal-1,'message',message) ORDER BY ordinal)
        FILTER (WHERE message IS NOT NULL),'[]') INTO issues FROM checked;

    IF NOT p_commit OR jsonb_array_length(issues)>0 THEN
        RETURN jsonb_build_object('http_status',CASE WHEN p_commit THEN 409 ELSE 200 END,
            'count',jsonb_array_length(p_rows),'issues',issues,'message','请根据预览核对导入结果。');
    END IF;

    WITH inserted AS (
        INSERT INTO equipment(code,name,laboratory_id,model,purchased_on,accepted_on,responsible_person,purpose,qualification_requirement)
        SELECT btrim(d->>'code'),btrim(d->>'name'),p_lab,btrim(d->>'model'),(d->>'purchased_on')::DATE,
            (d->>'accepted_on')::DATE,btrim(d->>'responsible_person'),btrim(d->>'purpose'),btrim(d->>'qualification_requirement')
        FROM jsonb_array_elements(p_rows) d ORDER BY btrim(d->>'code') RETURNING *
    )
    INSERT INTO resource_archive_history(laboratory_id,actor_id,action,after_data)
    SELECT p_lab,p_actor,'equipment',to_jsonb(inserted) FROM inserted;
    RETURN jsonb_build_object('http_status',201,'count',jsonb_array_length(p_rows),'message','设备已批量入库。');
EXCEPTION WHEN unique_violation THEN
    RETURN jsonb_build_object('http_status',409,'message','设备编号已被使用，请重新预览本批次。');
END; $$;

ALTER TABLE reservations ADD COLUMN IF NOT EXISTS participants JSONB NOT NULL DEFAULT '[]';

CREATE OR REPLACE FUNCTION has_laboratory_admission(lab BIGINT, person JSONB)
RETURNS BOOLEAN LANGUAGE sql STABLE AS $$
    SELECT EXISTS(SELECT 1 FROM laboratory_admissions a WHERE a.laboratory_id=lab AND
        ((person->>'role'='student' AND a.student_id::TEXT=person->>'id' AND EXISTS(SELECT 1 FROM students s WHERE s.id=a.student_id)) OR
         (person->>'role'='teacher' AND a.local_account_id::TEXT=person->>'id' AND EXISTS(SELECT 1 FROM local_accounts u WHERE u.id=a.local_account_id AND u.role='teacher'))));
$$;

CREATE OR REPLACE FUNCTION preview_class_roster(p_lab BIGINT,p_role TEXT,p_user BIGINT,p_accounts JSONB)
RETURNS JSONB LANGUAGE plpgsql STABLE AS $$
DECLARE roster JSONB;
BEGIN
    IF NOT has_laboratory_admission(p_lab,jsonb_build_object('role',p_role,'id',p_user::TEXT)) THEN
        RETURN jsonb_build_object('http_status',403,'message','负责人尚未获得该实验室准入。');
    END IF;
    WITH accounts AS (
        SELECT btrim(value) AS account, min(ordinal) AS position, count(*)-1 AS duplicates
        FROM jsonb_array_elements_text(p_accounts) WITH ORDINALITY AS r(value,ordinal)
        GROUP BY btrim(value)
    )
    SELECT jsonb_agg(jsonb_build_object('account',r.account,'duplicates',r.duplicates,
        'status',CASE WHEN s.id IS NULL THEN 'unmatched'
                      WHEN p_role='student' AND s.id=p_user THEN 'owner'
                      WHEN a.student_id IS NULL THEN 'not_admitted' ELSE 'admitted' END,
        'name',CASE WHEN a.student_id IS NOT NULL THEN s.name END) ORDER BY r.position)
    INTO roster FROM accounts r LEFT JOIN students s ON s.campus_id=r.account
    LEFT JOIN laboratory_admissions a ON a.laboratory_id=p_lab AND a.student_id=s.id;
    RETURN jsonb_build_object('http_status',200,'students',COALESCE(roster,'[]'));
END; $$;

CREATE OR REPLACE FUNCTION resource_conditions(actor BIGINT, lab BIGINT, operation TEXT, data JSONB)
RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE target BIGINT; category BIGINT; day DATE; person JSONB; person_id BIGINT; person_role TEXT;
    grant_permission BOOLEAN; booking RECORD; related_lab BIGINT; cancelled JSONB:='[]'; result JSONB;
    category_labs BIGINT[]:='{}'; revoked_labs BIGINT[]:='{}';
    previous_openings INT4MULTIRANGE; proposed_openings INT4MULTIRANGE;
    removed_openings INT4MULTIRANGE; opening_preview JSONB;
BEGIN
    IF NOT can_manage_lab(actor,lab) THEN
        RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
    END IF;
    IF operation IN ('opening','permission','category') THEN
        target:=NULLIF(data->>'equipment_id','')::BIGINT;
        category:=NULLIF(data->>'category_id','')::BIGINT;
    END IF;
    FOR related_lab IN
        SELECT l.id FROM laboratories l WHERE l.id=lab OR (
            operation='permission' AND category IS NOT NULL AND can_manage_lab(actor,l.id) AND (
                EXISTS(SELECT 1 FROM equipment e WHERE e.laboratory_id=l.id AND e.category_id=category) OR
                EXISTS(SELECT 1 FROM equipment_qualifications q WHERE q.laboratory_id=l.id AND q.category_id=category)
            )
        ) ORDER BY l.id FOR UPDATE
    LOOP
        PERFORM id FROM local_accounts WHERE id=actor FOR SHARE;
        IF NOT can_manage_lab(actor,related_lab) THEN
            IF related_lab=lab THEN
                RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
            END IF;
            CONTINUE;
        END IF;
        IF category IS NOT NULL AND (
            EXISTS(SELECT 1 FROM equipment e WHERE e.laboratory_id=related_lab AND e.category_id=category) OR
            EXISTS(SELECT 1 FROM equipment_qualifications q WHERE q.laboratory_id=related_lab AND q.category_id=category)
        ) THEN
            category_labs:=array_append(category_labs,related_lab);
        END IF;
    END LOOP;
    IF target IS NOT NULL AND NOT EXISTS(SELECT 1 FROM equipment WHERE id=target AND laboratory_id=lab) THEN
        RETURN jsonb_build_object('http_status',404,'message','未找到本实验室设备。');
    END IF;
    IF operation='overview' THEN
        WITH local_categories AS (
            SELECT category_id FROM equipment WHERE laboratory_id=lab AND category_id IS NOT NULL
            UNION SELECT category_id FROM equipment_qualifications WHERE laboratory_id=lab
        ), category_scopes AS (
            SELECT scope.category_id::TEXT,scope.laboratory_id::TEXT,l.code,l.name,sum(scope.device_count) AS device_count
            FROM (
                SELECT e.category_id,e.laboratory_id,count(*) AS device_count
                FROM equipment e WHERE e.category_id IN(SELECT category_id FROM local_categories)
                GROUP BY e.category_id,e.laboratory_id
                UNION ALL
                SELECT DISTINCT q.category_id,q.laboratory_id,0 FROM equipment_qualifications q
                WHERE q.category_id IN(SELECT category_id FROM local_categories)
            ) scope JOIN laboratories l ON l.id=scope.laboratory_id
            WHERE can_manage_lab(actor,l.id) GROUP BY scope.category_id,scope.laboratory_id,l.code,l.name
        )
        SELECT jsonb_build_object(
            'access_requirement',l.access_requirement,
            'equipment',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',e.id::TEXT,'code',e.code,'name',e.name,'category_id',e.category_id::TEXT,'qualification_requirement',e.qualification_requirement) ORDER BY e.code) FROM equipment e WHERE e.laboratory_id=lab),'[]'),
            'categories',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',c.id::TEXT,'code',c.code,'name',c.name) ORDER BY c.code) FROM equipment_categories c),'[]'),
            'category_scopes',COALESCE((SELECT jsonb_agg(s ORDER BY s.code,s.category_id) FROM category_scopes s),'[]'),
            'people',COALESCE((SELECT jsonb_agg(p ORDER BY p.role,p.account) FROM (
                SELECT id::TEXT AS id,name,campus_id AS account,'student' AS role FROM students
                UNION ALL SELECT id::TEXT,name,account,role FROM local_accounts WHERE role='teacher') p),'[]'),
            'openings',COALESCE((SELECT jsonb_agg(o ORDER BY o.opening_date,o.resource_type,o.resource_id,o.start_minute) FROM (
                SELECT 'laboratory' AS resource_type,laboratory_id::TEXT AS resource_id,opening_date,start_minute,end_minute FROM laboratory_openings WHERE laboratory_id=lab
                UNION ALL SELECT 'equipment',o.equipment_id::TEXT,o.opening_date,o.start_minute,o.end_minute FROM equipment_openings o JOIN equipment e ON e.id=o.equipment_id WHERE e.laboratory_id=lab) o),'[]'),
            'permissions',COALESCE((SELECT jsonb_agg(p) FROM (
                SELECT 'admission' AS type,NULL::TEXT AS equipment_id,NULL::TEXT AS category_id,lab::TEXT AS laboratory_id,
                    CASE WHEN student_id IS NULL THEN 'teacher' ELSE 'student' END AS role,
                    COALESCE(student_id,local_account_id)::TEXT AS person_id FROM laboratory_admissions WHERE laboratory_id=lab
                UNION ALL SELECT 'qualification',q.equipment_id::TEXT,q.category_id::TEXT,COALESCE(q.laboratory_id,lab)::TEXT,
                    CASE WHEN q.student_id IS NULL THEN 'teacher' ELSE 'student' END,COALESCE(q.student_id,q.local_account_id)::TEXT
                FROM equipment_qualifications q
                WHERE q.equipment_id IN(SELECT id FROM equipment WHERE laboratory_id=lab) OR EXISTS(
                    SELECT 1 FROM category_scopes s WHERE s.category_id=q.category_id::TEXT
                        AND s.laboratory_id=q.laboratory_id::TEXT)) p),'[]'))
            INTO result FROM laboratories l WHERE l.id=lab;
        RETURN result||jsonb_build_object('http_status',200);
    ELSIF operation='student' THEN
        IF jsonb_typeof(data->'campus_id') IS DISTINCT FROM 'string' OR
           jsonb_typeof(data->'name') IS DISTINCT FROM 'string' OR
           length(btrim(data->>'campus_id')) NOT BETWEEN 1 AND 128 OR
           length(btrim(data->>'name')) NOT BETWEEN 1 AND 128 THEN
            RETURN jsonb_build_object('http_status',400,'message','学号和姓名均须填写 1—128 个字符。');
        END IF;
        INSERT INTO students(campus_id,name) VALUES(btrim(data->>'campus_id'),btrim(data->>'name'))
        ON CONFLICT(campus_id) DO NOTHING;
        SELECT id INTO person_id FROM students WHERE campus_id=btrim(data->>'campus_id');
        INSERT INTO laboratory_admissions(laboratory_id,student_id) VALUES(lab,person_id)
        ON CONFLICT DO NOTHING;
        RETURN jsonb_build_object('http_status',200,'message','学生已加入本实验室。','cancelled_reservation_ids','[]'::JSONB);
    ELSIF operation='opening' THEN
        day:=(data->>'date')::DATE;
        IF day IS NULL OR jsonb_typeof(data->'windows') IS DISTINCT FROM 'array' THEN RAISE check_violation; END IF;
        IF EXISTS(SELECT 1 FROM jsonb_array_elements(data->'windows') w WHERE jsonb_typeof(w->'start_minute') IS DISTINCT FROM 'number' OR jsonb_typeof(w->'end_minute') IS DISTINCT FROM 'number') THEN RAISE check_violation; END IF;
        IF target IS NULL THEN
            IF EXISTS (
                SELECT 1 FROM jsonb_to_recordset(data->'windows') w(start_minute INT,end_minute INT)
                WHERE w.start_minute<0 OR w.end_minute>1440 OR w.start_minute>=w.end_minute
                   OR w.start_minute%30<>0 OR w.end_minute%30<>0
            ) THEN RAISE check_violation; END IF;
            SELECT COALESCE(range_agg(int4range(start_minute,end_minute)),'{}')
            INTO previous_openings FROM laboratory_openings WHERE laboratory_id=lab AND opening_date=day;
            SELECT COALESCE(range_agg(int4range(start_minute,end_minute)),'{}')
            INTO proposed_openings FROM jsonb_to_recordset(data->'windows') w(start_minute INT,end_minute INT);
            removed_openings:=previous_openings-proposed_openings;
            IF removed_openings<>'{}'::INT4MULTIRANGE OR data ? 'confirmation' THEN
                WITH device_openings AS (
                    SELECT e.id,e.code,e.name,range_agg(int4range(o.start_minute,o.end_minute)) AS periods
                    FROM equipment_openings o JOIN equipment e ON e.id=o.equipment_id
                    WHERE e.laboratory_id=lab AND o.opening_date=day GROUP BY e.id
                ), impacts AS (
                    SELECT id,code,name,periods*removed_openings AS removed,periods-removed_openings AS remaining
                    FROM device_openings WHERE periods && removed_openings
                )
                SELECT jsonb_build_object(
                    'date',day,'previous',previous_openings::TEXT,'proposed',proposed_openings::TEXT,
                    'removed',ARRAY(SELECT jsonb_build_object('start_minute',lower(r),'end_minute',upper(r))
                        FROM unnest(removed_openings) r),
                    'impacts',COALESCE(jsonb_agg(jsonb_build_object(
                        'id',id::TEXT,'code',code,'name',name,
                        'removed',ARRAY(SELECT jsonb_build_object('start_minute',lower(r),'end_minute',upper(r)) FROM unnest(removed) r),
                        'remaining',ARRAY(SELECT jsonb_build_object('start_minute',lower(r),'end_minute',upper(r)) FROM unnest(remaining) r)
                    ) ORDER BY code),'[]'::JSONB)
                ) INTO opening_preview FROM impacts;
                IF data->'preview'='true'::JSONB THEN
                    RETURN jsonb_build_object('http_status',200,'confirmation',opening_preview);
                END IF;
                IF data->'confirmation' IS DISTINCT FROM opening_preview THEN
                    RAISE EXCEPTION '开放安排已变化或尚未确认，请重新预览并确认移除。';
                END IF;
                DELETE FROM equipment_openings o
                USING jsonb_array_elements(opening_preview->'impacts') i
                WHERE o.equipment_id=(i->>'id')::BIGINT AND o.opening_date=day;
                INSERT INTO equipment_openings
                SELECT (i->>'id')::BIGINT,day,w.start_minute,w.end_minute
                FROM jsonb_array_elements(opening_preview->'impacts') i
                CROSS JOIN LATERAL jsonb_to_recordset(i->'remaining') w(start_minute INT,end_minute INT);
            ELSIF data->'preview'='true'::JSONB THEN
                RETURN jsonb_build_object('http_status',200,'confirmation',NULL);
            END IF;
            DELETE FROM laboratory_openings WHERE laboratory_id=lab AND opening_date=day;
            INSERT INTO laboratory_openings SELECT lab,day,(w->>'start_minute')::INT,(w->>'end_minute')::INT FROM jsonb_array_elements(data->'windows') w;
        ELSE
            DELETE FROM equipment_openings WHERE equipment_id=target AND opening_date=day;
            INSERT INTO equipment_openings SELECT target,day,(w->>'start_minute')::INT,(w->>'end_minute')::INT FROM jsonb_array_elements(data->'windows') w;
        END IF;
        IF EXISTS(SELECT 1 FROM equipment_openings o JOIN equipment e ON e.id=o.equipment_id CROSS JOIN LATERAL generate_series(o.start_minute,o.end_minute-30,30) m
            WHERE e.laboratory_id=lab AND o.opening_date=day AND NOT EXISTS(SELECT 1 FROM laboratory_openings l WHERE l.laboratory_id=lab AND l.opening_date=day AND l.start_minute<=m AND l.end_minute>=m+30)) THEN
            RAISE EXCEPTION '设备开放安排必须在实验室开放时间内，请先调整设备安排。';
        END IF;
        IF EXISTS(SELECT 1 FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id CROSS JOIN LATERAL generate_series(b.start_minute,b.end_minute-30,30) m
            WHERE b.status='confirmed' AND COALESCE(b.laboratory_id,e.laboratory_id)=lab AND b.booking_date=day
            AND (b.booking_date+b.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>clock_timestamp()
            AND (NOT EXISTS(SELECT 1 FROM laboratory_openings o WHERE o.laboratory_id=lab AND o.opening_date=day AND o.start_minute<=m AND o.end_minute>=m+30)
                OR (b.equipment_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM equipment_openings o WHERE o.equipment_id=b.equipment_id AND o.opening_date=day AND o.start_minute<=m AND o.end_minute>=m+30)))) THEN
            RAISE EXCEPTION '开放调整会影响有效预约，请保留其完整时段。';
        END IF;
    ELSIF operation='requirement' THEN
        IF jsonb_typeof(data->'access_requirement') IS DISTINCT FROM 'string' THEN RAISE check_violation; END IF;
        IF EXISTS(SELECT 1 FROM laboratories WHERE id=lab AND access_requirement IS DISTINCT FROM btrim(data->>'access_requirement')) AND EXISTS(
            SELECT 1 FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id WHERE COALESCE(b.laboratory_id,e.laboratory_id)=lab AND b.status='confirmed'
            AND (b.booking_date+b.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>clock_timestamp()) THEN RAISE EXCEPTION '存在有效预约，暂不能直接修改实验室准入说明。'; END IF;
        UPDATE laboratories SET access_requirement=btrim(data->>'access_requirement') WHERE id=lab;
    ELSIF operation='category' THEN
        IF target IS NULL THEN RAISE check_violation; END IF;
        IF category IS NULL THEN
            IF jsonb_typeof(data->'code') IS DISTINCT FROM 'string' OR btrim(data->>'code')='' OR jsonb_typeof(data->'name') IS DISTINCT FROM 'string' OR btrim(data->>'name')='' THEN RAISE check_violation; END IF;
            INSERT INTO equipment_categories(code,name) VALUES(btrim(data->>'code'),btrim(data->>'name')) RETURNING id INTO category;
        ELSIF NOT EXISTS(SELECT 1 FROM equipment_categories WHERE id=category) THEN RAISE check_violation; END IF;
        IF EXISTS(SELECT 1 FROM equipment WHERE id=target AND category_id IS DISTINCT FROM category) AND EXISTS(
            SELECT 1 FROM reservations WHERE status='confirmed' AND (equipment_id=target OR laboratory_id=lab)
            AND (booking_date+end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>clock_timestamp()) THEN RAISE EXCEPTION '存在有效预约，暂不能修改设备类别。'; END IF;
        UPDATE equipment SET category_id=category WHERE id=target;
    ELSIF operation='permission' THEN
        person:=data->'person'; person_id:=(person->>'id')::BIGINT; person_role:=person->>'role';
        IF jsonb_typeof(person->'id') IS DISTINCT FROM 'string' OR jsonb_typeof(data->'grant') IS DISTINCT FROM 'boolean' THEN RAISE check_violation; END IF;
        grant_permission:=(data->>'grant')::BOOLEAN;
        IF person_role='student' THEN PERFORM id FROM students WHERE id=person_id FOR SHARE;
        ELSIF person_role='teacher' THEN PERFORM id FROM local_accounts WHERE id=person_id AND role='teacher' FOR SHARE;
        ELSE RAISE check_violation; END IF;
        IF NOT FOUND THEN RAISE check_violation; END IF;
        IF data->>'type'='admission' THEN
            IF target IS NOT NULL OR category IS NOT NULL THEN RAISE check_violation; END IF;
            IF grant_permission THEN
                INSERT INTO laboratory_admissions(laboratory_id,student_id,local_account_id) VALUES(lab,CASE WHEN person_role='student' THEN person_id END,CASE WHEN person_role='teacher' THEN person_id END) ON CONFLICT DO NOTHING;
            ELSE
                DELETE FROM laboratory_admissions WHERE laboratory_id=lab AND ((person_role='student' AND student_id=person_id) OR (person_role='teacher' AND local_account_id=person_id));
            END IF;
        ELSIF data->>'type'='qualification' THEN
            IF num_nonnulls(target,category)<>1 THEN RAISE check_violation; END IF;
            IF category IS NOT NULL THEN
                IF NOT lab=ANY(category_labs) THEN RAISE check_violation; END IF;
                IF grant_permission THEN
                    INSERT INTO equipment_qualifications(category_id,laboratory_id,student_id,local_account_id)
                    SELECT category,l.lab_id,CASE WHEN person_role='student' THEN person_id END,CASE WHEN person_role='teacher' THEN person_id END
                    FROM unnest(category_labs) l(lab_id)
                    WHERE EXISTS(SELECT 1 FROM equipment e WHERE e.laboratory_id=l.lab_id AND e.category_id=category)
                    ON CONFLICT DO NOTHING;
                ELSE
                    WITH removed AS (
                        DELETE FROM equipment_qualifications q WHERE q.category_id=category
                            AND q.laboratory_id=ANY(category_labs)
                            AND ((person_role='student' AND q.student_id=person_id) OR
                                 (person_role='teacher' AND q.local_account_id=person_id))
                        RETURNING q.laboratory_id
                    )
                    SELECT COALESCE(array_agg(laboratory_id),'{}') INTO revoked_labs FROM removed;
                END IF;
            ELSIF grant_permission THEN
                INSERT INTO equipment_qualifications(equipment_id,student_id,local_account_id)
                VALUES(target,CASE WHEN person_role='student' THEN person_id END,CASE WHEN person_role='teacher' THEN person_id END) ON CONFLICT DO NOTHING;
            ELSE
                DELETE FROM equipment_qualifications q WHERE q.equipment_id=target AND
                    ((person_role='student' AND q.student_id=person_id) OR (person_role='teacher' AND q.local_account_id=person_id));
            END IF;
        ELSE RAISE check_violation; END IF;
        IF NOT grant_permission THEN
            FOR booking IN SELECT b.*,COALESCE(b.laboratory_id,e.laboratory_id) AS lab_id,e AS device FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
                WHERE b.status='confirmed' AND (category IS NOT NULL OR COALESCE(b.laboratory_id,e.laboratory_id)=lab)
                AND (b.booking_date+b.start_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>clock_timestamp()
                AND (
                    (data->>'type'='admission' AND (((person_role='student' AND b.student_id=person_id) OR (person_role='teacher' AND b.local_account_id=person_id))
                        OR b.participants @> jsonb_build_array(jsonb_build_object('role',person_role,'id',person_id::TEXT))))
                    OR (data->>'type'='qualification' AND ((person_role='student' AND b.student_id=person_id) OR (person_role='teacher' AND b.local_account_id=person_id))
                        AND (b.equipment_id=target OR (e.category_id=category AND e.laboratory_id=ANY(revoked_labs))))
                ) AND NOT EXISTS(SELECT 1 FROM usage_records u WHERE u.reservation_id=b.id) ORDER BY b.id FOR UPDATE OF b LOOP
                IF EXISTS(SELECT 1 FROM usage_records WHERE reservation_id=booking.id) THEN CONTINUE; END IF;
                IF NOT has_laboratory_admission(booking.lab_id,jsonb_build_object('role',CASE WHEN booking.student_id IS NULL THEN 'teacher' ELSE 'student' END,'id',COALESCE(booking.student_id,booking.local_account_id)::TEXT)) OR
                    EXISTS(SELECT 1 FROM jsonb_array_elements(booking.participants) p WHERE NOT has_laboratory_admission(booking.lab_id,p)) OR
                    (booking.equipment_id IS NOT NULL AND NOT has_equipment_qualification(booking.device,booking.student_id,booking.local_account_id)) THEN
                    UPDATE reservations SET status='cancelled',cancellation_source='system',cancellation_reason='使用权限已撤销，预约条件不再满足',cancelled_at=clock_timestamp() WHERE id=booking.id;
                    cancelled:=cancelled||jsonb_build_array(booking.id::TEXT);
                END IF;
            END LOOP;
        END IF;
    ELSE RETURN jsonb_build_object('http_status',400,'message','未知使用条件操作。');
    END IF;
    RETURN jsonb_build_object('http_status',200,'message','使用条件已保存。','cancelled_reservation_ids',cancelled);
EXCEPTION
    WHEN raise_exception THEN RETURN jsonb_build_object('http_status',409,'message',SQLERRM);
    WHEN unique_violation THEN RETURN jsonb_build_object('http_status',409,'message','类别编号或开放区间重复。');
    WHEN check_violation OR foreign_key_violation OR invalid_text_representation OR datetime_field_overflow OR invalid_datetime_format OR numeric_value_out_of_range OR not_null_violation OR invalid_parameter_value THEN
        RETURN jsonb_build_object('http_status',400,'message','请检查人员、资源、日期及半小时时段。');
END; $$;

ALTER TABLE reservations ADD COLUMN IF NOT EXISTS purpose TEXT NOT NULL DEFAULT '';

CREATE OR REPLACE FUNCTION book_laboratory(
    p_lab BIGINT, p_role TEXT, p_user BIGINT, p_date DATE,
    p_start INTEGER, p_end INTEGER, p_purpose TEXT, p_people JSONB, p_reservation BIGINT
) RETURNS TABLE(http_status INTEGER, message TEXT, reservation_id BIGINT, booking JSONB)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    lab_state TEXT;
    created_id BIGINT;
    person JSONB;
    person_id BIGINT;
    person_name TEXT;
    person_account TEXT;
    people JSONB:='[]';
BEGIN
    IF p_date IS NULL OR p_start IS NULL OR p_end IS NULL OR p_start<0 OR p_end>1440 OR
       p_start>=p_end OR p_start%30<>0 OR p_end%30<>0 OR
       (p_reservation IS NULL AND btrim(COALESCE(p_purpose,''))='') OR
       jsonb_typeof(p_people) IS DISTINCT FROM 'array' THEN
        RETURN QUERY SELECT 400,'请填写实验用途和有效的半小时时段。',NULL::BIGINT,NULL::JSONB; RETURN;
    END IF;
    SELECT status INTO lab_state FROM laboratories WHERE id=p_lab FOR UPDATE;
    IF NOT FOUND THEN RETURN QUERY SELECT 404,'未找到该实验室。',NULL::BIGINT,NULL::JSONB; RETURN; END IF;
    IF lab_state<>'active' OR EXISTS(SELECT 1 FROM equipment WHERE laboratory_id=p_lab AND status<>'active') THEN
        RETURN QUERY SELECT 409,'实验室已关闭或室内有停用设备，请联系管理员协调。',NULL::BIGINT,NULL::JSONB; RETURN;
    END IF;
    IF p_role='student' THEN PERFORM id FROM students WHERE id=p_user FOR SHARE;
    ELSIF p_role='teacher' THEN PERFORM id FROM local_accounts WHERE id=p_user AND role='teacher' FOR SHARE;
    ELSE RETURN QUERY SELECT 403,'仅学生和教师可以预约实验室。',NULL::BIGINT,NULL::JSONB; RETURN; END IF;
    IF NOT FOUND THEN RETURN QUERY SELECT 403,'当前身份已失效，请重新登录。',NULL::BIGINT,NULL::JSONB; RETURN; END IF;
    IF NOT has_laboratory_admission(p_lab,jsonb_build_object('role',p_role,'id',p_user::TEXT)) THEN
        RETURN QUERY SELECT 403,'负责人尚未获得该实验室准入。',NULL::BIGINT,NULL::JSONB; RETURN;
    END IF;
    FOR person IN SELECT value FROM jsonb_array_elements(p_people) LOOP
        IF p_reservation IS NOT NULL THEN
            IF NOT has_laboratory_admission(p_lab,person) THEN
                RETURN QUERY SELECT 403,'参与者未登记或缺少该实验室准入：'||COALESCE(person->>'account',person->>'id',''),NULL::BIGINT,NULL::JSONB; RETURN;
            END IF;
            CONTINUE;
        END IF;
        IF jsonb_typeof(person->'account') IS DISTINCT FROM 'string' OR btrim(person->>'account')='' THEN
            RETURN QUERY SELECT 400,'参与者须填写有效的学生学号或教师账号。',NULL::BIGINT,NULL::JSONB; RETURN;
        END IF;
        IF person->>'role'='student' THEN
            SELECT id,name,campus_id INTO person_id,person_name,person_account FROM students WHERE campus_id=btrim(person->>'account') FOR SHARE;
        ELSIF person->>'role'='teacher' THEN
            SELECT id,name,account INTO person_id,person_name,person_account FROM local_accounts WHERE account=btrim(person->>'account') AND role='teacher' FOR SHARE;
        ELSE RETURN QUERY SELECT 400,'参与者身份仅可为学生或教师。',NULL::BIGINT,NULL::JSONB; RETURN; END IF;
        IF NOT FOUND OR NOT has_laboratory_admission(p_lab,jsonb_build_object('role',person->>'role','id',person_id::TEXT)) THEN
            RETURN QUERY SELECT 403,'参与者未登记或缺少该实验室准入：'||btrim(person->>'account'),NULL::BIGINT,NULL::JSONB; RETURN;
        END IF;
        IF NOT people @> jsonb_build_array(jsonb_build_object('role',person->>'role','id',person_id::TEXT)) AND NOT (person->>'role'=p_role AND person_id=p_user) THEN
            people:=people||jsonb_build_array(jsonb_build_object('role',person->>'role','id',person_id::TEXT,'account',person_account,'name',person_name));
        END IF;
    END LOOP;
    IF (p_date+p_start*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'<=clock_timestamp() THEN
        RETURN QUERY SELECT 400,'预约开始时间必须在未来。',NULL::BIGINT,NULL::JSONB; RETURN;
    END IF;
    IF EXISTS(SELECT 1 FROM generate_series(p_start,p_end-30,30) minute WHERE NOT EXISTS(
        SELECT 1 FROM laboratory_openings o WHERE o.laboratory_id=p_lab AND o.opening_date=p_date AND o.start_minute<=minute AND o.end_minute>=minute+30)) THEN
        RETURN QUERY SELECT 409,'预约区间未完整落在实验室开放时段内。',NULL::BIGINT,NULL::JSONB; RETURN;
    END IF;
    PERFORM check_reservation_owner_slot(p_role,p_user,p_date,p_start,p_end,p_reservation);
    IF p_reservation IS NOT NULL THEN
        UPDATE reservations SET booking_date=p_date,start_minute=p_start,end_minute=p_end
        WHERE id=p_reservation;
        RETURN QUERY SELECT 200,'预约时间已更新。',p_reservation,
            jsonb_build_object('purpose',p_purpose,'participants',p_people); RETURN;
    END IF;
    INSERT INTO reservations(laboratory_id,student_id,local_account_id,booking_date,start_minute,end_minute,purpose,participants)
    VALUES(p_lab,CASE WHEN p_role='student' THEN p_user END,CASE WHEN p_role='teacher' THEN p_user END,p_date,p_start,p_end,btrim(p_purpose),people)
    RETURNING id INTO created_id;
    RETURN QUERY SELECT 201,'整室预约已确认。',created_id,jsonb_build_object('purpose',btrim(p_purpose),'participants',people);
EXCEPTION WHEN exclusion_violation THEN
    RETURN QUERY SELECT 409,SQLERRM,NULL::BIGINT,NULL::JSONB;
END; $$;

CREATE OR REPLACE FUNCTION book_laboratory(
    p_lab BIGINT, p_role TEXT, p_user BIGINT, p_date DATE,
    p_start INTEGER, p_end INTEGER, p_purpose TEXT, p_people JSONB
) RETURNS TABLE(http_status INTEGER, message TEXT, reservation_id BIGINT, booking JSONB)
LANGUAGE sql VOLATILE AS $$
    SELECT * FROM book_laboratory(p_lab,p_role,p_user,p_date,p_start,p_end,p_purpose,p_people,NULL);
$$;

CREATE OR REPLACE FUNCTION reschedule_reservation(
    p_reservation BIGINT, p_role TEXT, p_user BIGINT, p_date DATE, p_start INTEGER, p_end INTEGER
) RETURNS TABLE(http_status INTEGER, message TEXT)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
    original reservations%ROWTYPE;
BEGIN
    SELECT COALESCE(b.laboratory_id,e.laboratory_id) INTO target_lab
    FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
    WHERE b.id=p_reservation AND ((p_role='student' AND b.student_id=p_user) OR
          (p_role='teacher' AND b.local_account_id=p_user));
    IF NOT FOUND THEN
        RETURN QUERY SELECT 404,'未找到本人的该预约记录。'; RETURN;
    END IF;
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    SELECT * INTO original FROM reservations WHERE id=p_reservation FOR UPDATE;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 404,'未找到本人的该预约记录。'; RETURN;
    END IF;
    IF original.status<>'confirmed' OR
       (original.booking_date+original.start_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'<=clock_timestamp() OR
       EXISTS (SELECT 1 FROM usage_records WHERE reservation_id=p_reservation) THEN
        RETURN QUERY SELECT 409,'仅可改约尚未开始且未登记使用的有效预约。'; RETURN;
    END IF;
    IF original.equipment_id IS NOT NULL THEN
        RETURN QUERY SELECT b.http_status,b.message FROM
            book_equipment(original.equipment_id,p_role,p_user,p_date,p_start,p_end,p_reservation) b;
    ELSE
        RETURN QUERY SELECT b.http_status,b.message FROM
            book_laboratory(original.laboratory_id,p_role,p_user,p_date,p_start,p_end,
                original.purpose,original.participants,p_reservation) b;
    END IF;
END;
$$;

ALTER TABLE usage_records
    ADD COLUMN IF NOT EXISTS recorded_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS recorded_by JSONB,
    ADD COLUMN IF NOT EXISTS participants JSONB NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS operators JSONB NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress','pending_acceptance','rectification','completed')),
    ADD COLUMN IF NOT EXISTS ended_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS overtime_notified_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS handover_to BIGINT REFERENCES reservations(id),
    ADD COLUMN IF NOT EXISTS handover JSONB,
    ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS submitted_by JSONB,
    ADD COLUMN IF NOT EXISTS end_checks JSONB,
    ADD COLUMN IF NOT EXISTS review_revision INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS completed_by JSONB;

CREATE TABLE IF NOT EXISTS resource_faults (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    laboratory_id BIGINT NOT NULL REFERENCES laboratories(id),
    equipment_id BIGINT REFERENCES equipment(id),
    reservation_id BIGINT REFERENCES reservations(id),
    description TEXT NOT NULL CHECK (btrim(description)<>''),
    reporter JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'reported',
    revision INTEGER NOT NULL DEFAULT 0,
    reported_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    verified_by JSONB,
    verified_at TIMESTAMPTZ,
    verification_opinion TEXT
);

CREATE TABLE IF NOT EXISTS fault_attachments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault_id BIGINT NOT NULL REFERENCES resource_faults(id),
    name TEXT NOT NULL,
    content_type TEXT NOT NULL CHECK (content_type IN ('image/png','image/jpeg')),
    content BYTEA NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 5242880),
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS fault_reservation_impacts (
    fault_id BIGINT NOT NULL REFERENCES resource_faults(id),
    reservation_id BIGINT NOT NULL REFERENCES reservations(id),
    usage_id BIGINT REFERENCES usage_records(id),
    effect TEXT NOT NULL CHECK (effect IN ('cancelled','retained')),
    handling_note TEXT NOT NULL DEFAULT '',
    handled_by JSONB,
    handled_at TIMESTAMPTZ,
    PRIMARY KEY(fault_id,reservation_id)
);

CREATE TABLE IF NOT EXISTS fault_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault_id BIGINT NOT NULL REFERENCES resource_faults(id),
    reservation_id BIGINT REFERENCES reservations(id),
    action TEXT NOT NULL,
    actor JSONB NOT NULL,
    details JSONB NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

ALTER TABLE fault_events DROP CONSTRAINT IF EXISTS fault_events_action_check;
ALTER TABLE fault_events ADD CONSTRAINT fault_events_action_check
    CHECK (action IN ('report','attachment','dismiss','disable','handling','start','repair','repair_review','archive'));

CREATE TABLE IF NOT EXISTS fault_repairs (
    fault_id BIGINT PRIMARY KEY REFERENCES resource_faults(id),
    responsible_person TEXT NOT NULL CHECK (length(responsible_person) BETWEEN 1 AND 200),
    result TEXT NOT NULL CHECK (length(result) BETWEEN 1 AND 5000),
    status TEXT NOT NULL CHECK (status IN ('pending_review','rejected','passed')),
    recorded_by JSONB NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    reviewed_by JSONB,
    reviewed_at TIMESTAMPTZ,
    review_opinion TEXT
);

ALTER TABLE resource_faults DROP CONSTRAINT IF EXISTS resource_faults_status_check;
ALTER TABLE resource_faults ADD CONSTRAINT resource_faults_status_check CHECK (status IN ('reported','dismissed','confirmed','processing','pending_review','resolved','archived'));

UPDATE resource_faults f SET status=CASE r.status
    WHEN 'passed' THEN 'resolved' WHEN 'rejected' THEN 'processing' ELSE 'pending_review' END
FROM fault_repairs r WHERE r.fault_id=f.id AND f.status='confirmed';

CREATE OR REPLACE FUNCTION usage_record_details(p_reservation BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'id', u.id::TEXT, 'reservation_id', u.reservation_id::TEXT,
        'started_at', to_char(u.started_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS'),
        'recorded_at', to_char(u.recorded_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS'),
        'recorded_by', u.recorded_by, 'participants', u.participants, 'operators', u.operators,
        'status', u.status, 'ended_at', to_char(u.ended_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS'),
        'submitted_at', to_char(u.submitted_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS'),
        'submitted_by', u.submitted_by, 'end_checks', u.end_checks, 'handover',u.handover,
        'review_revision', u.review_revision,
        'completed_at', to_char(u.completed_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS'),
        'completed_by', u.completed_by,
        'fault_impacts', COALESCE((SELECT jsonb_agg(jsonb_build_object('fault_id',i.fault_id::TEXT,
            'effect',i.effect,'handling_note',i.handling_note,'handled_by',i.handled_by,
            'handled_at',to_char(i.handled_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ORDER BY i.fault_id)
            FROM fault_reservation_impacts i WHERE i.usage_id=u.id),'[]')
    ) FROM usage_records u WHERE u.reservation_id=p_reservation;
$$;

CREATE OR REPLACE FUNCTION start_reservation_usage(
    p_reservation BIGINT, p_role TEXT, p_user BIGINT, data JSONB
) RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
    booking reservations%ROWTYPE;
    owner JSONB;
    person JSONB;
    people JSONB := '[]';
    operators JSONB := '[]';
    person_name TEXT;
    person_account TEXT;
    person_id BIGINT;
    device equipment%ROWTYPE;
    actual_start TIMESTAMPTZ;
    observed_at TIMESTAMPTZ;
    booking_start TIMESTAMPTZ;
    booking_end TIMESTAMPTZ;
BEGIN
    SELECT COALESCE(b.laboratory_id,e.laboratory_id) INTO target_lab
    FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
    WHERE b.id=p_reservation AND
        ((p_role='student' AND b.student_id=p_user) OR
         (p_role='teacher' AND b.local_account_id=p_user));
    IF NOT FOUND THEN
        RETURN jsonb_build_object('http_status',404,'message','未找到本人的该预约记录。');
    END IF;
    -- Use the same laboratory-first lock order as reservation and permission changes.
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    SELECT * INTO booking FROM reservations b WHERE b.id=p_reservation FOR UPDATE;
    IF booking.status<>'confirmed' THEN
        RETURN jsonb_build_object('http_status',409,'message','已取消的预约不能开始使用。');
    END IF;
    IF EXISTS(SELECT 1 FROM usage_records WHERE reservation_id=p_reservation) THEN
        RETURN jsonb_build_object('http_status',409,'message','该预约已登记使用，请查询原记录。');
    END IF;
    IF jsonb_typeof(data->'participants') IS DISTINCT FROM 'array' OR
       jsonb_typeof(data->'operators') IS DISTINCT FROM 'array' THEN
        RETURN jsonb_build_object('http_status',400,'message','请提交到场人员和设备操作者列表。');
    END IF;
    observed_at := clock_timestamp();
    booking_start := (booking.booking_date+booking.start_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai';
    booking_end := (booking.booking_date+booking.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai';
    IF observed_at<booking_start OR observed_at>=booking_end THEN
        RETURN jsonb_build_object('http_status',409,'message','请在预约时段内登记开始使用。');
    END IF;
    actual_start := observed_at;
    IF data ? 'started_at' THEN
        IF jsonb_typeof(data->'started_at') IS DISTINCT FROM 'string' OR
           data->>'started_at' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$' THEN
            RETURN jsonb_build_object('http_status',400,'message','实际开始时间格式应为 YYYY-MM-DD HH:MM:SS（北京时间）。');
        END IF;
        actual_start := (data->>'started_at')::TIMESTAMP AT TIME ZONE 'Asia/Shanghai';
        IF actual_start<booking_start OR actual_start>=booking_end OR actual_start>observed_at THEN
            RETURN jsonb_build_object('http_status',400,'message','实际开始时间须在预约时段内，且不能晚于当前时间。');
        END IF;
    END IF;
    IF EXISTS(SELECT 1 FROM laboratories WHERE id=target_lab AND status<>'active') OR
       EXISTS(SELECT 1 FROM equipment WHERE status<>'active' AND
           (id=booking.equipment_id OR (booking.laboratory_id IS NOT NULL AND laboratory_id=target_lab))) THEN
        RETURN jsonb_build_object('http_status',409,'message','实验室已关闭或预约范围内有停用设备。');
    END IF;
    owner := jsonb_build_object('role',p_role,'id',p_user::TEXT);
    FOR person IN SELECT value FROM jsonb_array_elements(jsonb_build_array(owner)||(data->'participants')) LOOP
        IF jsonb_typeof(person) IS DISTINCT FROM 'object' OR
           jsonb_typeof(person->'id') IS DISTINCT FROM 'string' OR
           person->>'id' !~ '^[1-9][0-9]{0,17}$' OR
           COALESCE(person->>'role','') NOT IN ('student','teacher') THEN
            RETURN jsonb_build_object('http_status',400,'message','到场人员须提供有效身份和本地编号。');
        END IF;
        person_id := (person->>'id')::BIGINT;
        IF NOT (person->>'role'=p_role AND person_id=p_user) AND
           NOT booking.participants @> jsonb_build_array(jsonb_build_object('role',person->>'role','id',person_id::TEXT)) THEN
            RETURN jsonb_build_object('http_status',403,'message','到场人员须来自该预约登记的负责人及参与者。');
        END IF;
        IF person->>'role'='student' THEN
            SELECT name,campus_id INTO person_name,person_account FROM students WHERE id=person_id FOR SHARE;
        ELSE
            SELECT name,account INTO person_name,person_account FROM local_accounts WHERE id=person_id AND role='teacher' FOR SHARE;
        END IF;
        IF NOT FOUND OR NOT has_laboratory_admission(target_lab,person) THEN
            RETURN jsonb_build_object('http_status',403,'message','到场人员身份或实验室准入已失效。');
        END IF;
        person := jsonb_build_object('role',person->>'role','id',person_id::TEXT,'account',person_account,'name',person_name);
        IF NOT people @> jsonb_build_array(person) THEN
            people := people||jsonb_build_array(person);
        END IF;
        IF person->>'role'=p_role AND person_id=p_user THEN owner := person; END IF;
    END LOOP;
    FOR person IN SELECT value FROM jsonb_array_elements(data->'operators') LOOP
        IF jsonb_typeof(person) IS DISTINCT FROM 'object' OR
           jsonb_typeof(person->'equipment_id') IS DISTINCT FROM 'string' OR
           person->>'equipment_id' !~ '^[1-9][0-9]{0,17}$' OR
           jsonb_typeof(person->'id') IS DISTINCT FROM 'string' OR
           person->>'id' !~ '^[1-9][0-9]{0,17}$' OR
           COALESCE(person->>'role','') NOT IN ('student','teacher') THEN
            RETURN jsonb_build_object('http_status',400,'message','请填写设备编号和实际操作者身份。');
        END IF;
        SELECT * INTO device FROM equipment WHERE id=(person->>'equipment_id')::BIGINT AND
            ((booking.equipment_id IS NOT NULL AND id=booking.equipment_id) OR
             (booking.laboratory_id IS NOT NULL AND laboratory_id=target_lab));
        IF NOT FOUND THEN
            RETURN jsonb_build_object('http_status',403,'message','操作者登记的设备不在本次预约范围内。');
        END IF;
        SELECT value INTO person FROM jsonb_array_elements(people) value
        WHERE value->>'role'=person->>'role' AND value->>'id'=person->>'id';
        IF NOT FOUND THEN
            RETURN jsonb_build_object('http_status',403,'message','设备操作者须已登记到场。');
        END IF;
        IF NOT has_equipment_qualification(device,
            CASE WHEN person->>'role'='student' THEN (person->>'id')::BIGINT END,
            CASE WHEN person->>'role'='teacher' THEN (person->>'id')::BIGINT END) THEN
            RETURN jsonb_build_object('http_status',403,'message','实际操作者缺少该设备或所属类别的使用资格。');
        END IF;
        person := person||jsonb_build_object('equipment_id',device.id::TEXT,'equipment_code',device.code,'equipment_name',device.name);
        IF NOT operators @> jsonb_build_array(person) THEN operators := operators||jsonb_build_array(person); END IF;
    END LOOP;
    IF booking.equipment_id IS NOT NULL AND NOT operators @>
        jsonb_build_array(jsonb_build_object('equipment_id',booking.equipment_id::TEXT,'role',p_role,'id',p_user::TEXT)) THEN
        RETURN jsonb_build_object('http_status',400,'message','单台设备预约须登记负责人为实际操作者。');
    END IF;
    INSERT INTO usage_records(reservation_id,started_at,recorded_at,recorded_by,participants,operators)
    VALUES(p_reservation,actual_start,observed_at,owner,people,operators);
    RETURN jsonb_build_object('http_status',201,'message','已登记开始使用。','usage',usage_record_details(p_reservation));
EXCEPTION
    WHEN check_violation OR invalid_text_representation OR datetime_field_overflow OR invalid_datetime_format OR numeric_value_out_of_range THEN
        RETURN jsonb_build_object('http_status',400,'message','请检查人员、设备和实际开始时间。');
END; $$;

CREATE TABLE IF NOT EXISTS usage_checklists (
    laboratory_id BIGINT PRIMARY KEY REFERENCES laboratories(id),
    revision INTEGER NOT NULL,
    items JSONB NOT NULL,
    updated_by BIGINT NOT NULL REFERENCES local_accounts(id),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS usage_attachments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usage_id BIGINT NOT NULL REFERENCES usage_records(id),
    name TEXT NOT NULL,
    content_type TEXT NOT NULL CHECK (content_type IN ('image/png','image/jpeg')),
    content BYTEA NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 5242880),
    uploaded_by JSONB NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION usage_checklist(p_lab BIGINT) RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object('revision',COALESCE(c.revision,0),'items',COALESCE(c.items,'[]'::jsonb))
    FROM laboratories l LEFT JOIN usage_checklists c ON c.laboratory_id=l.id WHERE l.id=p_lab;
$$;

CREATE OR REPLACE FUNCTION configure_usage_checklist(p_admin BIGINT,p_lab BIGINT,p_save BOOLEAN,data JSONB)
RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    current_config JSONB;
    item JSONB;
    items JSONB := '[]';
    keys TEXT[] := '{}';
BEGIN
    PERFORM id FROM laboratories WHERE id=p_lab FOR UPDATE;
    IF NOT can_manage_lab(p_admin,p_lab) THEN
        RETURN jsonb_build_object('http_status',403,'message','无权维护该实验室的检查项。');
    END IF;
    current_config := usage_checklist(p_lab);
    IF NOT p_save THEN RETURN jsonb_build_object('http_status',200,'checklist',current_config); END IF;
    IF jsonb_typeof(data->'revision') IS DISTINCT FROM 'number' OR data->>'revision' !~ '^[0-9]+$' OR
       jsonb_typeof(data->'items') IS DISTINCT FROM 'array' THEN
        RETURN jsonb_build_object('http_status',400,'message','请提供检查项版本和列表。');
    END IF;
    IF data->'revision' <> current_config->'revision' THEN
        RETURN jsonb_build_object('http_status',409,'message','检查项已更新，请重新读取配置。');
    END IF;
    IF jsonb_array_length(data->'items')>50 THEN
        RETURN jsonb_build_object('http_status',400,'message','每个实验室最多配置 50 项检查。');
    END IF;
    FOR item IN SELECT value FROM jsonb_array_elements(data->'items') LOOP
        IF jsonb_typeof(item) IS DISTINCT FROM 'object' OR
           jsonb_typeof(item->'id') IS DISTINCT FROM 'string' OR item->>'id' !~ '^[A-Za-z0-9_-]{1,64}$' OR
           jsonb_typeof(item->'label') IS DISTINCT FROM 'string' OR btrim(item->>'label')='' OR length(item->>'label')>200 OR
           COALESCE(item->>'kind','') NOT IN ('text','boolean') OR
           jsonb_typeof(item->'required') IS DISTINCT FROM 'boolean' OR
           jsonb_typeof(item->'photo_required') IS DISTINCT FROM 'boolean' OR item->>'id'=ANY(keys) THEN
            RETURN jsonb_build_object('http_status',400,'message','检查项须有唯一编号、名称、类型和必填及照片设置。');
        END IF;
        keys := array_append(keys,item->>'id');
        items := items||jsonb_build_array(jsonb_build_object('id',item->>'id','label',btrim(item->>'label'),
            'kind',item->>'kind','required',item->'required','photo_required',item->'photo_required'));
    END LOOP;
    INSERT INTO usage_checklists(laboratory_id,revision,items,updated_by)
    VALUES(p_lab,(current_config->>'revision')::INTEGER+1,items,p_admin)
    ON CONFLICT(laboratory_id) DO UPDATE SET revision=EXCLUDED.revision,items=EXCLUDED.items,
        updated_by=p_admin,updated_at=clock_timestamp();
    RETURN jsonb_build_object('http_status',200,'message','检查项已保存。','checklist',usage_checklist(p_lab));
END; $$;

CREATE OR REPLACE FUNCTION usage_attachment_details(p_usage BIGINT) RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT COALESCE(jsonb_agg(jsonb_build_object('id',a.id::TEXT,'name',a.name,'content_type',a.content_type,
        'size',octet_length(a.content),'uploaded_by',a.uploaded_by,
        'uploaded_at',to_char(a.uploaded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ORDER BY a.id),'[]')
    FROM usage_attachments a WHERE a.usage_id=p_usage;
$$;

CREATE OR REPLACE FUNCTION next_usage_reservation(p_reservation BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN next.student_id IS NOT DISTINCT FROM b.student_id AND
                     next.local_account_id IS NOT DISTINCT FROM b.local_account_id THEN NULL
                ELSE jsonb_build_object('reservation_id',next.id::TEXT,
                    'starts_at',to_char(next.booking_date+next.start_minute*interval '1 minute','YYYY-MM-DD HH24:MI:SS'),
                    'recipient',jsonb_build_object('role',CASE WHEN next.student_id IS NULL THEN 'teacher' ELSE 'student' END,
                        'id',COALESCE(next.student_id,next.local_account_id)::TEXT,
                        'account',COALESCE(s.campus_id,a.account),'name',COALESCE(s.name,a.name))) END
    FROM reservations b LEFT JOIN equipment target ON target.id=b.equipment_id
    JOIN LATERAL (
        SELECT r.* FROM reservations r
        WHERE r.status='confirmed' AND r.id<>b.id
          AND (r.equipment_id=b.equipment_id OR r.laboratory_id=COALESCE(b.laboratory_id,target.laboratory_id))
          AND r.booking_date+r.start_minute*interval '1 minute' >= b.booking_date+b.end_minute*interval '1 minute'
          AND (r.booking_date+r.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>statement_timestamp()
        ORDER BY r.booking_date,r.start_minute,r.id LIMIT 1
    ) next ON true
    LEFT JOIN students s ON s.id=next.student_id
    LEFT JOIN local_accounts a ON a.id=next.local_account_id
    WHERE b.id=p_reservation AND (s.id IS NOT NULL OR a.role='teacher');
$$;

CREATE OR REPLACE FUNCTION usage_handover(p_reservation BIGINT,p_role TEXT,p_user BIGINT,operation TEXT,data JSONB)
RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    booking reservations%ROWTYPE;
    used usage_records%ROWTYPE;
    target_lab BIGINT;
    owner JSONB;
    config JSONB;
    item JSONB;
    answer JSONB;
    checks JSONB := '[]';
    attachment JSONB;
    attachment_id BIGINT;
    photo_ids JSONB;
    content BYTEA;
    actual_end TIMESTAMPTZ;
    observed_at TIMESTAMPTZ;
    field TEXT;
    keys TEXT[] := '{}';
    can_manage BOOLEAN;
    successor JSONB;
    transfer JSONB;
BEGIN
    SELECT * INTO booking FROM reservations WHERE id=p_reservation;
    IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到该使用记录。'); END IF;
    target_lab := COALESCE(booking.laboratory_id,(SELECT laboratory_id FROM equipment WHERE id=booking.equipment_id));
    -- Configuration, start and end submissions serialize on the laboratory before the reservation.
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    SELECT * INTO booking FROM reservations WHERE id=p_reservation FOR UPDATE;
    can_manage := p_role='administrator' AND can_manage_lab(p_user,target_lab);
    IF NOT COALESCE((p_role='student' AND booking.student_id=p_user AND EXISTS(SELECT 1 FROM students WHERE id=p_user)) OR
            (p_role='teacher' AND booking.local_account_id=p_user AND EXISTS(SELECT 1 FROM local_accounts WHERE id=p_user AND role='teacher')),false) THEN
        IF operation<>'overview' OR NOT can_manage THEN
            RETURN jsonb_build_object('http_status',CASE WHEN p_role='administrator' THEN 403 ELSE 404 END,'message','无权访问该使用记录。');
        END IF;
    END IF;
    SELECT * INTO used FROM usage_records WHERE reservation_id=p_reservation FOR UPDATE;
    IF NOT FOUND THEN RETURN jsonb_build_object('http_status',409,'message','请先登记开始使用。'); END IF;
    config := usage_checklist(target_lab);
    IF used.status='in_progress' THEN successor:=next_usage_reservation(p_reservation); END IF;
    IF operation='overview' THEN
        RETURN jsonb_build_object('http_status',200,'usage',usage_record_details(p_reservation),'checklist',config,
            'attachments',usage_attachment_details(used.id),'next_reservation',successor);
    END IF;
    IF used.status<>'in_progress' THEN
        RETURN jsonb_build_object('http_status',409,'message','结束检查已提交，请读取原记录。');
    END IF;
    IF p_role='student' THEN
        SELECT jsonb_build_object('role',p_role,'id',id::TEXT,'account',campus_id,'name',name) INTO owner FROM students WHERE id=p_user;
    ELSE
        SELECT jsonb_build_object('role',p_role,'id',id::TEXT,'account',account,'name',name) INTO owner FROM local_accounts WHERE id=p_user;
    END IF;
    IF operation='attachment' THEN
        IF jsonb_typeof(data->'name') IS DISTINCT FROM 'string' OR btrim(data->>'name')='' OR length(data->>'name')>255 OR
           COALESCE(data->>'content_type','') NOT IN ('image/png','image/jpeg') OR
           jsonb_typeof(data->'data_base64') IS DISTINCT FROM 'string' OR length(data->>'data_base64')>6990508 OR
           data->>'data_base64' !~ '^[A-Za-z0-9+/]+={0,2}$' THEN
            RETURN jsonb_build_object('http_status',400,'message','请上传不超过 5 MiB 的 PNG 或 JPEG 照片，并填写文件名。');
        END IF;
        content := decode(data->>'data_base64','base64');
        IF octet_length(content) NOT BETWEEN 1 AND 5242880 OR
           (data->>'content_type'='image/png' AND substring(content FROM 1 FOR 8)<>decode('89504e470d0a1a0a','hex')) OR
           (data->>'content_type'='image/jpeg' AND substring(content FROM 1 FOR 3)<>decode('ffd8ff','hex')) THEN
            RETURN jsonb_build_object('http_status',400,'message','照片格式或大小无效。');
        END IF;
        IF (SELECT count(*) FROM usage_attachments WHERE usage_id=used.id)>=20 THEN
            RETURN jsonb_build_object('http_status',409,'message','每次使用最多上传 20 张照片。');
        END IF;
        INSERT INTO usage_attachments(usage_id,name,content_type,content,uploaded_by)
        VALUES(used.id,btrim(data->>'name'),data->>'content_type',content,owner) RETURNING id INTO attachment_id;
        SELECT value INTO attachment FROM jsonb_array_elements(usage_attachment_details(used.id)) WHERE value->>'id'=attachment_id::TEXT;
        RETURN jsonb_build_object('http_status',201,'attachment',attachment);
    END IF;
    IF operation='refresh-transfer' THEN
        IF used.handover_to IS NULL OR used.end_checks IS NULL OR
           (used.handover->>'reservation_id' IS NOT DISTINCT FROM successor->>'reservation_id' AND
            used.handover->>'starts_at' IS NOT DISTINCT FROM successor->>'starts_at') THEN
            RETURN jsonb_build_object('http_status',409,'message','当前交接对象未变化，请刷新记录。');
        END IF;
        observed_at := clock_timestamp();
        IF successor IS NOT NULL THEN
            transfer := successor||jsonb_build_object('sender',owner,
                'sent_at',to_char(observed_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
                'received_at',NULL);
        END IF;
        UPDATE usage_records SET handover_to=(successor->>'reservation_id')::BIGINT,handover=transfer,
            status=CASE WHEN transfer IS NULL THEN 'pending_acceptance' ELSE 'in_progress' END,
            submitted_at=CASE WHEN transfer IS NULL THEN observed_at END
        WHERE id=used.id;
        RETURN jsonb_build_object('http_status',200,
            'message',CASE WHEN transfer IS NULL THEN '结束检查已提交，等待管理员验收。' ELSE '交接对象已更新，等待接收人确认。' END,
            'usage',usage_record_details(p_reservation),'next_reservation',successor);
    END IF;
    IF operation NOT IN ('submit','end') THEN
        RETURN jsonb_build_object('http_status',400,'message','未知结束检查操作。');
    END IF;
    IF used.handover_to IS NOT NULL THEN
        RETURN jsonb_build_object('http_status',409,'message','结束信息已保存，请等待接收确认或更新交接对象。');
    END IF;
    IF jsonb_typeof(data->'ended_at') IS DISTINCT FROM 'string' OR
       data->>'ended_at' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$' THEN
        RETURN jsonb_build_object('http_status',400,'message','实际结束时间格式应为 YYYY-MM-DD HH:MM:SS（北京时间）。');
    END IF;
    actual_end := (data->>'ended_at')::TIMESTAMP AT TIME ZONE 'Asia/Shanghai';
    observed_at := clock_timestamp();
    IF actual_end<used.started_at OR actual_end>observed_at THEN
        RETURN jsonb_build_object('http_status',400,'message','实际结束时间不能早于开始时间或晚于当前时间。');
    END IF;
    IF used.ended_at IS NOT NULL AND actual_end<>used.ended_at THEN
        RETURN jsonb_build_object('http_status',409,'message','实际结束时间已登记，请刷新后继续。');
    END IF;
    IF operation='end' THEN
        UPDATE usage_records SET ended_at=actual_end,
            overtime_notified_at=COALESCE(overtime_notified_at,CASE WHEN actual_end>
                (booking.booking_date+booking.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai' THEN observed_at END)
        WHERE id=used.id;
        RETURN jsonb_build_object('http_status',200,'message','实际结束时间已登记，请完成结束检查。',
            'usage',usage_record_details(p_reservation),'next_reservation',successor);
    END IF;
    IF data->>'next_reservation_id' IS DISTINCT FROM successor->>'reservation_id' OR
       data->>'next_starts_at' IS DISTINCT FROM successor->>'starts_at' THEN
        RETURN jsonb_build_object('http_status',409,'message','接续预约已变化，请刷新后核对交接对象。');
    END IF;
    IF jsonb_typeof(data->'checklist_revision') IS DISTINCT FROM 'number' OR data->>'checklist_revision' !~ '^[0-9]+$' OR
       jsonb_typeof(data->'checks') IS DISTINCT FROM 'array' OR jsonb_typeof(data->'attachment_ids') IS DISTINCT FROM 'array' THEN
        RETURN jsonb_build_object('http_status',400,'message','请提供检查项版本、检查回答及照片列表。');
    END IF;
    IF data->'checklist_revision'<>config->'revision' THEN
        RETURN jsonb_build_object('http_status',409,'message','检查项已更新，请重新读取后填写。');
    END IF;
    FOREACH field IN ARRAY ARRAY['equipment_condition','environment_restoration','anomalies'] LOOP
        IF jsonb_typeof(data->field) IS DISTINCT FROM 'string' OR btrim(data->>field)='' OR length(data->>field)>5000 THEN
            RETURN jsonb_build_object('http_status',400,'message','设备状况、环境恢复和异常说明均须填写，无异常请填“无”。');
        END IF;
    END LOOP;
    IF data ? 'item_handover' AND (jsonb_typeof(data->'item_handover') IS DISTINCT FROM 'string' OR length(data->>'item_handover')>5000) THEN
        RETURN jsonb_build_object('http_status',400,'message','物品交接请填写文字说明。');
    END IF;
    FOR attachment IN SELECT value FROM jsonb_array_elements(data->'attachment_ids') LOOP
        IF jsonb_typeof(attachment) IS DISTINCT FROM 'string' OR attachment#>>'{}' !~ '^[1-9][0-9]{0,17}$' THEN
            RETURN jsonb_build_object('http_status',400,'message','照片编号无效。');
        END IF;
        IF NOT EXISTS(SELECT 1 FROM usage_attachments WHERE id=(attachment#>>'{}')::BIGINT AND usage_id=used.id) THEN
            RETURN jsonb_build_object('http_status',400,'message','照片须由本次使用记录上传。');
        END IF;
    END LOOP;
    FOR answer IN SELECT value FROM jsonb_array_elements(data->'checks') LOOP
        IF jsonb_typeof(answer) IS DISTINCT FROM 'object' OR jsonb_typeof(answer->'id') IS DISTINCT FROM 'string' OR
           NOT EXISTS(SELECT 1 FROM jsonb_array_elements(config->'items') v WHERE v->>'id'=answer->>'id') OR answer->>'id'=ANY(keys) THEN
            RETURN jsonb_build_object('http_status',400,'message','检查回答含未知或重复项目。');
        END IF;
        keys := array_append(keys,answer->>'id');
    END LOOP;
    FOR item IN SELECT value FROM jsonb_array_elements(config->'items') LOOP
        SELECT value INTO answer FROM jsonb_array_elements(data->'checks') WHERE value->>'id'=item->>'id';
        photo_ids := COALESCE(answer->'attachment_ids','[]');
        IF jsonb_typeof(photo_ids) IS DISTINCT FROM 'array' OR NOT data->'attachment_ids' @> photo_ids THEN
            RETURN jsonb_build_object('http_status',400,'message','检查项照片须包含在本次提交的照片列表内。');
        END IF;
        IF (item->>'photo_required')::BOOLEAN AND jsonb_array_length(photo_ids)=0 THEN
            RETURN jsonb_build_object('http_status',400,'message','请补充检查项要求的照片。');
        END IF;
        IF answer IS NULL OR NOT answer ? 'value' OR answer->'value'='null'::jsonb THEN
            IF (item->>'required')::BOOLEAN THEN RETURN jsonb_build_object('http_status',400,'message','请完成必填检查项。'); END IF;
        ELSIF (item->>'kind'='text' AND (jsonb_typeof(answer->'value')<>'string' OR btrim(answer->>'value')='' OR length(answer->>'value')>5000)) OR
              (item->>'kind'='boolean' AND jsonb_typeof(answer->'value')<>'boolean') THEN
            RETURN jsonb_build_object('http_status',400,'message','检查回答与项目类型不符或内容为空。');
        END IF;
        checks := checks||jsonb_build_array(item||jsonb_build_object('value',answer->'value','attachment_ids',photo_ids));
    END LOOP;
    IF successor IS NOT NULL THEN
        transfer := successor||jsonb_build_object('sender',owner,
            'sent_at',to_char(observed_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'received_at',NULL);
    END IF;
    UPDATE usage_records SET ended_at=actual_end,submitted_by=owner,
        status=CASE WHEN transfer IS NULL THEN 'pending_acceptance' ELSE 'in_progress' END,
        submitted_at=CASE WHEN transfer IS NULL THEN observed_at END,
        handover_to=(successor->>'reservation_id')::BIGINT,handover=transfer,
        overtime_notified_at=COALESCE(overtime_notified_at,CASE WHEN actual_end>
            (booking.booking_date+booking.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai' THEN observed_at END),
        end_checks=jsonb_build_object('checklist_revision',config->'revision','checks',checks,
            'equipment_condition',btrim(data->>'equipment_condition'),'environment_restoration',btrim(data->>'environment_restoration'),
            'anomalies',btrim(data->>'anomalies'),'item_handover',COALESCE(data->>'item_handover',''),
            'attachment_ids',data->'attachment_ids') WHERE id=used.id;
    RETURN jsonb_build_object('http_status',200,
        'message',CASE WHEN transfer IS NULL THEN '结束检查已提交，等待管理员验收。' ELSE '交接已发起，等待接收人确认。' END,
        'usage',usage_record_details(p_reservation),'next_reservation',successor);
EXCEPTION
    WHEN invalid_text_representation OR datetime_field_overflow OR invalid_datetime_format OR numeric_value_out_of_range THEN
        RETURN jsonb_build_object('http_status',400,'message','请检查时间、照片及检查回答的格式。');
END; $$;

CREATE OR REPLACE FUNCTION receive_usage_handover(
    p_target BIGINT,p_role TEXT,p_user BIGINT,p_source BIGINT DEFAULT NULL
) RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
    result JSONB;
    used usage_records%ROWTYPE;
    successor JSONB;
    confirmed_at TIMESTAMPTZ;
BEGIN
    SELECT COALESCE(b.laboratory_id,e.laboratory_id) INTO target_lab
    FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id WHERE b.id=p_target;
    IF target_lab IS NULL THEN RETURN jsonb_build_object('http_status',404,'message','未找到本人的该预约。'); END IF;
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    IF NOT EXISTS(SELECT 1 FROM reservations b WHERE b.id=p_target AND b.status='confirmed' AND
        ((p_role='student' AND b.student_id=p_user AND EXISTS(SELECT 1 FROM students WHERE id=p_user)) OR
         (p_role='teacher' AND b.local_account_id=p_user AND
            EXISTS(SELECT 1 FROM local_accounts WHERE id=p_user AND role='teacher')))) THEN
        RETURN jsonb_build_object('http_status',404,'message','未找到本人的该有效预约。');
    END IF;
    IF p_source IS NULL THEN
        SELECT COALESCE(jsonb_agg(jsonb_build_object(
            'reservation_id',b.id::TEXT,'resource_name',COALESCE(e.name,l.name),'resource_code',COALESCE(e.code,l.code),
            'ended_at',to_char(u.ended_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'sender',u.handover->'sender','sent_at',u.handover->'sent_at',
            'equipment_condition',u.end_checks->'equipment_condition','anomalies',u.end_checks->'anomalies',
            'item_handover',u.end_checks->'item_handover') ORDER BY u.ended_at,u.id),'[]'::JSONB)
        INTO result FROM usage_records u JOIN reservations b ON b.id=u.reservation_id
        LEFT JOIN equipment e ON e.id=b.equipment_id
        JOIN laboratories l ON l.id=target_lab
        WHERE u.handover_to=p_target AND u.status='in_progress'
          AND next_usage_reservation(b.id)->>'reservation_id'=p_target::TEXT
          AND next_usage_reservation(b.id)->>'starts_at'=u.handover->>'starts_at';
        RETURN jsonb_build_object('http_status',200,'incoming',result);
    END IF;
    SELECT * INTO used FROM usage_records WHERE reservation_id=p_source AND handover_to=p_target FOR UPDATE;
    IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到发给本人的该交接。'); END IF;
    IF used.handover->>'received_at' IS NOT NULL THEN
        RETURN jsonb_build_object('http_status',200,'message','已确认接收，结束检查已进入验收。');
    END IF;
    successor := next_usage_reservation(p_source);
    IF successor->>'reservation_id' IS DISTINCT FROM p_target::TEXT OR
       successor->>'starts_at' IS DISTINCT FROM used.handover->>'starts_at' THEN
        RETURN jsonb_build_object('http_status',409,'message','交接预约已变化，请刷新并联系交接人。');
    END IF;
    confirmed_at := clock_timestamp();
    UPDATE usage_records SET status='pending_acceptance',submitted_at=confirmed_at,
        handover=handover||jsonb_build_object('received_at',to_char(confirmed_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'))
    WHERE id=used.id;
    RETURN jsonb_build_object('http_status',200,'message','已确认接收，结束检查已进入验收。');
END; $$;

CREATE OR REPLACE FUNCTION notify_overtime_usage() RETURNS VOID LANGUAGE sql VOLATILE AS $$
    UPDATE usage_records u SET overtime_notified_at=statement_timestamp()
    FROM reservations b WHERE b.id=u.reservation_id AND b.status='confirmed'
      AND u.status='in_progress' AND u.ended_at IS NULL AND u.overtime_notified_at IS NULL
      AND (b.booking_date+b.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'<=statement_timestamp();
$$;

DROP FUNCTION IF EXISTS equipment_check_overview(BIGINT,BIGINT);

CREATE OR REPLACE FUNCTION equipment_check_overview(
    p_actor BIGINT,p_lab BIGINT,p_equipment BIGINT,p_from DATE,p_to DATE
)
RETURNS JSONB LANGUAGE plpgsql STABLE AS $$
DECLARE result JSONB;
BEGIN
    IF NOT can_manage_lab(p_actor,p_lab) THEN
        RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
    END IF;
    IF p_equipment IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM equipment WHERE id=p_equipment AND laboratory_id=p_lab
    ) THEN
        RETURN jsonb_build_object('http_status',404,'message','未找到本实验室设备。');
    END IF;
    WITH relevant AS (
        SELECT b.id,b.equipment_id,b.booking_date,b.student_id,b.local_account_id,
            u.started_at,u.ended_at,u.status,u.handover,u.operators,u.submitted_at
        FROM reservations b JOIN usage_records u ON u.reservation_id=b.id
        WHERE (b.laboratory_id=p_lab OR b.equipment_id IN(SELECT id FROM equipment WHERE laboratory_id=p_lab))
          AND (p_from IS NULL OR b.booking_date>=p_from)
          AND (p_to IS NULL OR b.booking_date<=p_to)
    )
    SELECT COALESCE(jsonb_agg(jsonb_build_object('id',e.id::TEXT,'code',e.code,'name',e.name,
        'status',e.status,'laboratory_status',l.status,'checks',COALESCE((
        SELECT jsonb_agg(jsonb_build_object('reservation_id',r.id::TEXT,'booking_date',r.booking_date,
            'owner_name',COALESCE(s.name,a.name),
            'started_at',to_char(r.started_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'ended_at',to_char(r.ended_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'submitted_at',to_char(r.submitted_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'progress',CASE WHEN r.status='completed' THEN 'accepted'
                WHEN r.status<>'in_progress' THEN 'submitted' WHEN r.ended_at IS NULL THEN 'in_use'
                WHEN r.handover IS NOT NULL THEN 'waiting_for_handover' ELSE 'unsubmitted' END,
            'review_status',r.status) ORDER BY r.started_at DESC,r.id DESC)
        FROM relevant r LEFT JOIN students s ON s.id=r.student_id LEFT JOIN local_accounts a ON a.id=r.local_account_id
        WHERE r.equipment_id=e.id OR (r.equipment_id IS NULL AND
            r.operators @> jsonb_build_array(jsonb_build_object('equipment_id',e.id::TEXT)))
        ),'[]'::JSONB)) ORDER BY e.code),'[]'::JSONB) INTO result
    FROM equipment e JOIN laboratories l ON l.id=e.laboratory_id
    WHERE l.id=p_lab AND (p_equipment IS NULL OR e.id=p_equipment);
    RETURN jsonb_build_object('http_status',200,'equipment',result);
END; $$;

CREATE TABLE IF NOT EXISTS usage_rectifications (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usage_id BIGINT NOT NULL REFERENCES usage_records(id),
    description TEXT NOT NULL CHECK (btrim(description)<>''),
    assignee JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'assigned' CHECK (status IN ('assigned','pending_review','resolved')),
    result TEXT,
    created_by JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    resolved_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS usage_review_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usage_id BIGINT NOT NULL REFERENCES usage_records(id),
    rectification_id BIGINT REFERENCES usage_rectifications(id),
    action TEXT NOT NULL CHECK (action IN ('accept','rectify','assign','result','recheck_pass','recheck_fail')),
    actor JSONB NOT NULL,
    details JSONB NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION usage_review_person(p_role TEXT,p_user BIGINT,p_lab BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object('role',p_role,'id',id::TEXT,'account',campus_id,'name',name)
    FROM students WHERE p_role='student' AND id=p_user
    UNION ALL
    SELECT jsonb_build_object('role',role,'id',id::TEXT,'account',account,'name',name)
    FROM local_accounts WHERE id=p_user AND role=p_role AND
        (role='teacher' OR (role='administrator' AND can_manage_lab(p_user,p_lab)));
$$;

CREATE OR REPLACE FUNCTION usage_rectification_details(p_id BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object('id',id::TEXT,'usage_id',usage_id::TEXT,'description',description,'assignee',assignee,
        'status',status,'result',result,'created_by',created_by,
        'created_at',to_char(created_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
        'updated_at',to_char(updated_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
        'resolved_at',to_char(resolved_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'))
    FROM usage_rectifications WHERE id=p_id;
$$;

CREATE OR REPLACE FUNCTION usage_review_history(p_usage BIGINT,p_issue BIGINT DEFAULT NULL)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT COALESCE(jsonb_agg(jsonb_build_object('id',id::TEXT,'rectification_id',rectification_id::TEXT,
        'action',action,'actor',actor,'details',details,
        'recorded_at',to_char(recorded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ORDER BY id),'[]')
    FROM usage_review_events WHERE usage_id=p_usage AND (p_issue IS NULL OR rectification_id=p_issue);
$$;

CREATE OR REPLACE FUNCTION usage_review_details(p_reservation BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object('usage',usage_record_details(p_reservation),
        'rectifications',COALESCE((SELECT jsonb_agg(usage_rectification_details(id) ORDER BY id)
            FROM usage_rectifications WHERE usage_id=u.id),'[]'),
        'history',usage_review_history(u.id)) FROM usage_records u WHERE reservation_id=p_reservation;
$$;

CREATE OR REPLACE FUNCTION managed_usage_reviews(p_admin BIGINT,p_lab BIGINT,p_status TEXT)
RETURNS JSONB LANGUAGE plpgsql STABLE AS $$
DECLARE result JSONB;
BEGIN
    IF usage_review_person('administrator',p_admin,p_lab) IS NULL THEN
        RETURN jsonb_build_object('http_status',403,'message','无权查询该实验室的验收记录。');
    END IF;
    IF p_status NOT IN ('','pending_acceptance','rectification','completed') THEN
        RETURN jsonb_build_object('http_status',400,'message','验收状态无效。');
    END IF;
    SELECT COALESCE(jsonb_agg(jsonb_build_object('usage',usage_record_details(b.id),
        'resource',jsonb_build_object('id',COALESCE(b.equipment_id,b.laboratory_id)::TEXT,
            'type',CASE WHEN b.equipment_id IS NULL THEN 'laboratory' ELSE 'equipment' END,
            'name',COALESCE(e.name,l.name),'code',COALESCE(e.code,l.code)),
        'can_review',b.local_account_id IS DISTINCT FROM p_admin,
        'open_rectification_count',(SELECT count(*) FROM usage_rectifications WHERE usage_id=u.id AND status<>'resolved'))
        ORDER BY u.submitted_at DESC,u.id DESC),'[]') INTO result
    FROM usage_records u JOIN reservations b ON b.id=u.reservation_id
    LEFT JOIN equipment e ON e.id=b.equipment_id JOIN laboratories l ON l.id=COALESCE(b.laboratory_id,e.laboratory_id)
    WHERE l.id=p_lab AND u.status<>'in_progress' AND (p_status='' OR u.status=p_status);
    RETURN jsonb_build_object('http_status',200,'handovers',result,'assignee_options',
        (SELECT COALESCE(jsonb_agg(person ORDER BY person->>'role',person->>'account'),'[]') FROM (
            SELECT usage_review_person('student',id,p_lab) AS person FROM students
            UNION ALL SELECT usage_review_person(role,id,p_lab) FROM local_accounts
        ) people WHERE person IS NOT NULL));
END; $$;

CREATE OR REPLACE FUNCTION assigned_usage_rectifications(p_role TEXT,p_user BIGINT)
RETURNS JSONB LANGUAGE plpgsql STABLE AS $$
BEGIN
    IF NOT ((p_role='student' AND EXISTS(SELECT 1 FROM students WHERE id=p_user)) OR
            EXISTS(SELECT 1 FROM local_accounts WHERE id=p_user AND role=p_role AND role IN ('teacher','administrator'))) THEN
        RETURN jsonb_build_object('http_status',403,'message','当前账号身份已失效。');
    END IF;
    RETURN jsonb_build_object('http_status',200,'rectifications',COALESCE((
        SELECT jsonb_agg(jsonb_build_object('rectification',usage_rectification_details(r.id),
            'reservation_id',u.reservation_id::TEXT,'usage_status',u.status,'review_revision',u.review_revision,
            'resource_name',COALESCE(e.name,l.name),'history',usage_review_history(u.id,r.id)) ORDER BY r.updated_at DESC,r.id DESC)
        FROM usage_rectifications r JOIN usage_records u ON u.id=r.usage_id JOIN reservations b ON b.id=u.reservation_id
        LEFT JOIN equipment e ON e.id=b.equipment_id JOIN laboratories l ON l.id=COALESCE(b.laboratory_id,e.laboratory_id)
        WHERE r.assignee->>'role'=p_role AND r.assignee->>'id'=p_user::TEXT
            AND usage_review_person(p_role,p_user,l.id) IS NOT NULL),'[]'));
END; $$;

CREATE OR REPLACE FUNCTION review_usage(
    p_reservation BIGINT,p_lab BIGINT,p_role TEXT,p_user BIGINT,operation TEXT,data JSONB
) RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    booking reservations%ROWTYPE;
    used usage_records%ROWTYPE;
    issue usage_rectifications%ROWTYPE;
    target_lab BIGINT;
    actor JSONB;
    person JSONB;
    item JSONB;
    entries JSONB := '[]';
    event_details JSONB;
    issue_id BIGINT;
    event_action TEXT;
    observed_at TIMESTAMPTZ;
    can_manage BOOLEAN;
BEGIN
    SELECT * INTO booking FROM reservations WHERE id=p_reservation;
    IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到该使用记录。'); END IF;
    target_lab := COALESCE(booking.laboratory_id,(SELECT laboratory_id FROM equipment WHERE id=booking.equipment_id));
    IF p_lab IS NOT NULL AND p_lab<>target_lab THEN
        RETURN jsonb_build_object('http_status',404,'message','使用记录不属于该实验室。');
    END IF;
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    SELECT * INTO booking FROM reservations WHERE id=p_reservation FOR UPDATE;
    SELECT * INTO used FROM usage_records WHERE reservation_id=p_reservation FOR UPDATE;
    actor := usage_review_person(p_role,p_user,target_lab);
    can_manage := p_role='administrator' AND actor IS NOT NULL;
    IF operation='overview' THEN
        IF NOT can_manage AND NOT COALESCE(actor IS NOT NULL AND
            ((p_role='student' AND booking.student_id=p_user) OR (p_role='teacher' AND booking.local_account_id=p_user)),false) THEN
            RETURN jsonb_build_object('http_status',CASE WHEN p_role='administrator' THEN 403 ELSE 404 END,'message','无权读取该验收记录。');
        END IF;
        IF used.id IS NULL THEN RETURN jsonb_build_object('http_status',409,'message','该预约尚未登记使用。'); END IF;
        RETURN jsonb_build_object('http_status',200,'can_review',can_manage AND booking.local_account_id IS DISTINCT FROM p_user,
            'review',usage_review_details(p_reservation));
    END IF;
    IF operation='result' THEN
        IF jsonb_typeof(data->'rectification_id') IS DISTINCT FROM 'string' OR data->>'rectification_id' !~ '^[1-9][0-9]{0,17}$' THEN
            RETURN jsonb_build_object('http_status',400,'message','整改编号无效。');
        END IF;
        SELECT * INTO issue FROM usage_rectifications WHERE id=(data->>'rectification_id')::BIGINT AND usage_id=used.id FOR UPDATE;
        IF issue.id IS NULL OR actor IS NULL OR issue.assignee->>'role'<>p_role OR issue.assignee->>'id'<>p_user::TEXT THEN
            RETURN jsonb_build_object('http_status',404,'message','未找到分派给本人的该整改任务。');
        END IF;
    ELSE
        IF NOT can_manage THEN RETURN jsonb_build_object('http_status',403,'message','仅所属实验室管理员可以验收或分派整改。'); END IF;
        IF booking.local_account_id=p_user THEN
            RETURN jsonb_build_object('http_status',403,'message','使用负责人不能自行验收或复查本次交接。');
        END IF;
    END IF;
    IF used.id IS NULL OR used.status='in_progress' THEN
        RETURN jsonb_build_object('http_status',409,'message','请先提交结束检查。');
    END IF;
    IF used.status='completed' THEN RETURN jsonb_build_object('http_status',409,'message','交接已完成，请读取原记录。'); END IF;
    IF jsonb_typeof(data->'revision') IS DISTINCT FROM 'number' OR data->>'revision' !~ '^[0-9]+$' THEN
        RETURN jsonb_build_object('http_status',400,'message','请提供当前验收版本。');
    END IF;
    IF data->'revision'<>to_jsonb(used.review_revision) THEN
        RETURN jsonb_build_object('http_status',409,'message','验收或整改记录已更新，请重新读取。');
    END IF;
    observed_at := clock_timestamp();
    IF operation='result' THEN
        IF used.status<>'rectification' OR issue.status<>'assigned' THEN
            RETURN jsonb_build_object('http_status',409,'message','该整改当前不接受处理结果，请读取原记录。');
        END IF;
        IF jsonb_typeof(data->'result') IS DISTINCT FROM 'string' OR btrim(data->>'result')='' OR length(data->>'result')>5000 THEN
            RETURN jsonb_build_object('http_status',400,'message','请填写 1—5000 字符的整改处理结果。');
        END IF;
        UPDATE usage_rectifications SET status='pending_review',result=btrim(data->>'result'),updated_at=observed_at WHERE id=issue.id;
        issue_id := issue.id;
        event_action := 'result';
        event_details := jsonb_build_object('result',btrim(data->>'result'));
    ELSE
        IF jsonb_typeof(data->'opinion') IS DISTINCT FROM 'string' OR btrim(data->>'opinion')='' OR length(data->>'opinion')>5000 THEN
            RETURN jsonb_build_object('http_status',400,'message','请填写 1—5000 字符的验收、分派或复查意见。');
        END IF;
        event_details := jsonb_build_object('opinion',btrim(data->>'opinion'));
        IF operation='accept' THEN
            IF EXISTS(SELECT 1 FROM usage_rectifications WHERE usage_id=used.id AND status<>'resolved') THEN
                RETURN jsonb_build_object('http_status',409,'message','关联整改尚未复查通过，不能完成交接。');
            END IF;
            IF used.status<>'pending_acceptance' THEN
                RETURN jsonb_build_object('http_status',409,'message','该使用当前不在待验收状态。');
            END IF;
            UPDATE usage_records SET status='completed',completed_at=observed_at,completed_by=actor WHERE id=used.id;
            event_action := 'accept';
        ELSIF operation='rectify' THEN
            IF jsonb_typeof(data->'issues') IS DISTINCT FROM 'array' THEN
                RETURN jsonb_build_object('http_status',400,'message','请提供整改问题和责任人列表。');
            END IF;
            IF jsonb_array_length(data->'issues') NOT BETWEEN 1 AND 50 THEN
                RETURN jsonb_build_object('http_status',400,'message','每次须分派 1—50 项整改。');
            END IF;
            -- Validate all assignees before creating any tasks.
            FOR item IN SELECT value FROM jsonb_array_elements(data->'issues') LOOP
                IF jsonb_typeof(item->'description') IS DISTINCT FROM 'string' OR btrim(item->>'description')='' OR length(item->>'description')>5000 OR
                   jsonb_typeof(item->'assignee'->'id') IS DISTINCT FROM 'string' OR item->'assignee'->>'id' !~ '^[1-9][0-9]{0,17}$' OR
                   COALESCE(item->'assignee'->>'role','') NOT IN ('student','teacher','administrator') THEN
                    RETURN jsonb_build_object('http_status',400,'message','整改须填写问题及有效责任人身份。');
                END IF;
                person := usage_review_person(item->'assignee'->>'role',(item->'assignee'->>'id')::BIGINT,target_lab);
                IF person IS NULL THEN RETURN jsonb_build_object('http_status',400,'message','整改责任人不存在或身份、管理范围已失效。'); END IF;
                entries := entries||jsonb_build_array(jsonb_build_object('description',btrim(item->>'description'),'assignee',person));
            END LOOP;
            FOR item IN SELECT value FROM jsonb_array_elements(entries) LOOP
                INSERT INTO usage_rectifications(usage_id,description,assignee,created_by,created_at,updated_at)
                VALUES(used.id,item->>'description',item->'assignee',actor,observed_at,observed_at);
            END LOOP;
            UPDATE usage_records SET status='rectification' WHERE id=used.id;
            event_action := 'rectify';
            event_details := event_details||jsonb_build_object('issues',entries);
        ELSIF operation IN ('assign','recheck') THEN
            IF jsonb_typeof(data->'rectification_id') IS DISTINCT FROM 'string' OR data->>'rectification_id' !~ '^[1-9][0-9]{0,17}$' THEN
                RETURN jsonb_build_object('http_status',400,'message','整改编号无效。');
            END IF;
            SELECT * INTO issue FROM usage_rectifications WHERE id=(data->>'rectification_id')::BIGINT AND usage_id=used.id FOR UPDATE;
            IF issue.id IS NULL THEN RETURN jsonb_build_object('http_status',404,'message','未找到该使用关联的整改。'); END IF;
            IF used.status<>'rectification' OR issue.status='resolved' THEN
                RETURN jsonb_build_object('http_status',409,'message','该整改已复查通过或当前状态不允许操作。');
            END IF;
            issue_id := issue.id;
            IF operation='assign' THEN
                IF jsonb_typeof(data->'assignee'->'id') IS DISTINCT FROM 'string' OR data->'assignee'->>'id' !~ '^[1-9][0-9]{0,17}$' OR
                   COALESCE(data->'assignee'->>'role','') NOT IN ('student','teacher','administrator') THEN
                    RETURN jsonb_build_object('http_status',400,'message','请提供有效整改责任人。');
                END IF;
                person := usage_review_person(data->'assignee'->>'role',(data->'assignee'->>'id')::BIGINT,target_lab);
                IF person IS NULL THEN RETURN jsonb_build_object('http_status',400,'message','整改责任人不存在或身份、管理范围已失效。'); END IF;
                UPDATE usage_rectifications SET assignee=person,status='assigned',result=NULL,updated_at=observed_at WHERE id=issue.id;
                event_action := 'assign';
                event_details := event_details||jsonb_build_object('previous_assignee',issue.assignee,'assignee',person,'previous_result',issue.result);
            ELSE
                IF issue.status<>'pending_review' THEN RETURN jsonb_build_object('http_status',409,'message','请等待责任人提交处理结果后复查。'); END IF;
                IF COALESCE(data->>'decision','') NOT IN ('pass','fail') THEN RETURN jsonb_build_object('http_status',400,'message','复查结论须为 pass 或 fail。'); END IF;
                IF data->>'decision'='pass' THEN
                    UPDATE usage_rectifications SET status='resolved',updated_at=observed_at,resolved_at=observed_at WHERE id=issue.id;
                    IF NOT EXISTS(SELECT 1 FROM usage_rectifications WHERE usage_id=used.id AND status<>'resolved') THEN
                        UPDATE usage_records SET status='completed',completed_at=observed_at,completed_by=actor WHERE id=used.id;
                    END IF;
                    event_action := 'recheck_pass';
                ELSE
                    UPDATE usage_rectifications SET status='assigned',updated_at=observed_at WHERE id=issue.id;
                    event_action := 'recheck_fail';
                END IF;
                event_details := event_details||jsonb_build_object('result',issue.result,'assignee',issue.assignee);
            END IF;
        ELSE RETURN jsonb_build_object('http_status',400,'message','未知验收操作。'); END IF;
    END IF;
    UPDATE usage_records SET review_revision=review_revision+1 WHERE id=used.id;
    INSERT INTO usage_review_events(usage_id,rectification_id,action,actor,details,recorded_at)
    VALUES(used.id,issue_id,event_action,actor,event_details||jsonb_build_object('revision',used.review_revision+1),observed_at);
    IF operation='result' THEN
        RETURN jsonb_build_object('http_status',200,'message','整改结果已提交，等待管理员复查。',
            'rectification',usage_rectification_details(issue.id),'usage_status','rectification','review_revision',used.review_revision+1);
    END IF;
    RETURN jsonb_build_object('http_status',200,'message','验收处理已保存。','review',usage_review_details(p_reservation));
EXCEPTION
    WHEN invalid_text_representation OR numeric_value_out_of_range THEN
        RETURN jsonb_build_object('http_status',400,'message','请检查验收版本、整改及责任人编号。');
END; $$;

CREATE OR REPLACE FUNCTION fault_details(p_fault BIGINT,p_role TEXT,p_user BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object('id',f.id::TEXT,'laboratory_id',f.laboratory_id::TEXT,
        'resource',jsonb_build_object('type',CASE WHEN f.equipment_id IS NULL THEN 'laboratory' ELSE 'equipment' END,
            'id',COALESCE(f.equipment_id,f.laboratory_id)::TEXT,'code',COALESCE(e.code,l.code),
            'name',COALESCE(e.name,l.name),'status',COALESCE(e.status,l.status),'laboratory_status',l.status),
        'reservation_id',f.reservation_id::TEXT,'description',f.description,'reporter',f.reporter,
        'status',f.status,'revision',f.revision,
        'reported_at',to_char(f.reported_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
        'verified_by',f.verified_by,'verification_opinion',f.verification_opinion,
        'verified_at',to_char(f.verified_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
        'repair',(SELECT jsonb_build_object('responsible_person',r.responsible_person,'result',r.result,
            'status',r.status,'recorded_by',r.recorded_by,'reviewed_by',r.reviewed_by,'review_opinion',r.review_opinion,
            'recorded_at',to_char(r.recorded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'reviewed_at',to_char(r.reviewed_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'))
            FROM fault_repairs r WHERE r.fault_id=f.id),
        'attachments',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',a.id::TEXT,'name',a.name,
            'content_type',a.content_type,'size',octet_length(a.content),
            'uploaded_at',to_char(a.uploaded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ORDER BY a.id)
            FROM fault_attachments a WHERE a.fault_id=f.id),'[]'),
        'impacts',COALESCE((SELECT jsonb_agg(jsonb_build_object('reservation_id',i.reservation_id::TEXT,
            'usage_id',i.usage_id::TEXT,'effect',i.effect,'handling_note',i.handling_note,'handled_by',i.handled_by,
            'handled_at',to_char(i.handled_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ORDER BY i.reservation_id)
            FROM fault_reservation_impacts i JOIN reservations b ON b.id=i.reservation_id WHERE i.fault_id=f.id AND
                (p_role='administrator' OR (p_role='student' AND b.student_id=p_user) OR
                 (p_role='teacher' AND b.local_account_id=p_user))),'[]'),
        'history',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',h.id::TEXT,'action',h.action,
            'reservation_id',h.reservation_id::TEXT,'actor',h.actor,
            'details',CASE WHEN p_role='administrator' THEN h.details ELSE h.details-'cancel_reservation_ids'-'retain_reservation_ids' END,
            'recorded_at',to_char(h.recorded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ORDER BY h.id)
            FROM fault_events h LEFT JOIN reservations b ON b.id=h.reservation_id WHERE h.fault_id=f.id AND
                (h.reservation_id IS NULL OR p_role='administrator' OR (p_role='student' AND b.student_id=p_user) OR
                 (p_role='teacher' AND b.local_account_id=p_user))),'[]'))
    FROM resource_faults f JOIN laboratories l ON l.id=f.laboratory_id LEFT JOIN equipment e ON e.id=f.equipment_id
    WHERE f.id=p_fault;
$$;

CREATE OR REPLACE FUNCTION fault_impact_preview(p_fault BIGINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    WITH affected AS (
        SELECT b.*,u.id AS usage_id,u.status AS usage_status,
            CASE WHEN u.id IS NULL THEN 'cancel' ELSE 'retain' END AS effect,
            COALESCE(e.name,l.name) AS resource_name,s.name AS student_name,s.campus_id,a.name AS account_name,a.account
        FROM resource_faults f JOIN reservations b ON b.status='confirmed'
        LEFT JOIN equipment e ON e.id=b.equipment_id LEFT JOIN usage_records u ON u.reservation_id=b.id
        JOIN laboratories l ON l.id=COALESCE(b.laboratory_id,e.laboratory_id)
        LEFT JOIN students s ON s.id=b.student_id LEFT JOIN local_accounts a ON a.id=b.local_account_id
        WHERE f.id=p_fault AND l.id=f.laboratory_id AND
            (f.equipment_id IS NULL OR b.laboratory_id=f.laboratory_id OR b.equipment_id=f.equipment_id) AND
            ((b.booking_date+b.end_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>clock_timestamp()
                OR (u.status='in_progress' AND u.ended_at IS NULL))
    )
    SELECT jsonb_build_object('cancel_reservation_ids',COALESCE(jsonb_agg(id::TEXT ORDER BY id) FILTER(WHERE effect='cancel'),'[]'),
        'retain_reservation_ids',COALESCE(jsonb_agg(id::TEXT ORDER BY id) FILTER(WHERE effect='retain'),'[]'),
        'reservations',COALESCE(jsonb_agg(jsonb_build_object('id',id::TEXT,'date',booking_date,'start_minute',start_minute,
            'end_minute',end_minute,'resource_name',resource_name,'effect',effect,'usage_id',usage_id::TEXT,'usage_status',usage_status,
            'owner',jsonb_build_object('role',CASE WHEN student_id IS NULL THEN 'teacher' ELSE 'student' END,
                'id',COALESCE(student_id,local_account_id)::TEXT,'name',COALESCE(student_name,account_name),
                'account',COALESCE(campus_id,account))) ORDER BY id),'[]')) FROM affected;
$$;

CREATE OR REPLACE FUNCTION manage_fault(
    p_fault BIGINT,p_lab BIGINT,p_role TEXT,p_user BIGINT,operation TEXT,data JSONB
) RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    report resource_faults%ROWTYPE;
    booking reservations%ROWTYPE;
    target_lab BIGINT;
    target_device BIGINT;
    linked_booking BIGINT;
    actor JSONB;
    can_manage BOOLEAN;
    is_reporter BOOLEAN;
    impact JSONB;
    item JSONB;
    attachment_id BIGINT;
    content BYTEA;
    resource_state TEXT;
    observed_at TIMESTAMPTZ;
    decision TEXT;
    repair_status TEXT;
    restore_resource BOOLEAN;
    event_details JSONB;
BEGIN
    IF operation='create' THEN
        IF jsonb_typeof(data->'resource_id') IS DISTINCT FROM 'string' OR data->>'resource_id' !~ '^[1-9][0-9]{0,17}$' OR
           COALESCE(data->>'resource_type','') NOT IN ('laboratory','equipment') OR
           jsonb_typeof(data->'description') IS DISTINCT FROM 'string' OR btrim(data->>'description')='' OR length(data->>'description')>5000 OR
           (data ? 'reservation_id' AND (jsonb_typeof(data->'reservation_id') IS DISTINCT FROM 'string' OR data->>'reservation_id' !~ '^[1-9][0-9]{0,17}$')) THEN
            RETURN jsonb_build_object('http_status',400,'message','请填写资源、故障描述及有效的关联预约编号。');
        END IF;
        IF data->>'resource_type'='equipment' THEN
            target_device := (data->>'resource_id')::BIGINT;
            SELECT laboratory_id INTO target_lab FROM equipment WHERE id=target_device;
        ELSE target_lab := (data->>'resource_id')::BIGINT; END IF;
        linked_booking := (data->>'reservation_id')::BIGINT;
    ELSIF operation IN ('managed','mine') THEN
        target_lab := p_lab;
    ELSE
        SELECT * INTO report FROM resource_faults WHERE id=p_fault;
        IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到该故障记录。'); END IF;
        target_lab := report.laboratory_id;
        target_device := report.equipment_id;
    END IF;
    IF p_lab IS NOT NULL AND p_lab IS DISTINCT FROM target_lab THEN
        RETURN jsonb_build_object('http_status',404,'message','故障记录不属于该实验室。');
    END IF;
    IF operation<>'mine' THEN
        -- Fault, booking, arrival and permission writes share the laboratory-first lock order.
        PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
        IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到目标实验室或设备。'); END IF;
    END IF;
    actor := usage_review_person(p_role,p_user,target_lab);
    IF actor IS NULL AND operation='mine' AND p_role='administrator' THEN
        SELECT jsonb_build_object('role',role,'id',id::TEXT,'account',account,'name',name) INTO actor
        FROM local_accounts WHERE id=p_user AND role='administrator';
    END IF;
    IF actor IS NULL THEN
        RETURN jsonb_build_object('http_status',403,'message','当前身份或实验室管理权限已失效。');
    END IF;
    can_manage := p_role='administrator' AND operation<>'mine';
    IF operation IN ('managed','mine') THEN
        IF operation='managed' AND NOT can_manage THEN RETURN jsonb_build_object('http_status',403,'message','仅所属管理员可查看实验室故障。'); END IF;
        IF COALESCE(data->>'status','') NOT IN ('','reported','dismissed','confirmed','processing','pending_review','resolved','archived') THEN
            RETURN jsonb_build_object('http_status',400,'message','故障状态筛选无效。');
        END IF;
        RETURN jsonb_build_object('http_status',200,'faults',COALESCE((SELECT jsonb_agg(fault_details(f.id,p_role,p_user) ORDER BY f.id DESC)
            FROM resource_faults f WHERE (CASE WHEN operation='managed' THEN f.laboratory_id=target_lab
                ELSE f.reporter->>'role'=p_role AND f.reporter->>'id'=p_user::TEXT END)
            AND (COALESCE(data->>'status','')='' OR f.status=data->>'status')
            AND (p_role<>'administrator' OR can_manage_lab(p_user,f.laboratory_id))),'[]'));
    END IF;
    IF operation='create' THEN
        IF linked_booking IS NOT NULL THEN
            SELECT * INTO booking FROM reservations WHERE id=linked_booking FOR UPDATE;
            IF NOT FOUND OR COALESCE(booking.laboratory_id,(SELECT laboratory_id FROM equipment WHERE id=booking.equipment_id))<>target_lab OR
                (target_device IS NOT NULL AND booking.equipment_id IS NOT NULL AND booking.equipment_id<>target_device) THEN
                RETURN jsonb_build_object('http_status',404,'message','关联预约不包含目标资源。');
            END IF;
        END IF;
        IF NOT can_manage THEN
            IF linked_booking IS NULL OR NOT COALESCE((p_role='student' AND booking.student_id=p_user) OR
                (p_role='teacher' AND booking.local_account_id=p_user),false) THEN
                RETURN jsonb_build_object('http_status',404,'message','请关联本人使用中的预约。');
            END IF;
            IF NOT EXISTS(SELECT 1 FROM usage_records WHERE reservation_id=linked_booking AND status IN ('in_progress','pending_acceptance','rectification')) THEN
                RETURN jsonb_build_object('http_status',409,'message','仅可在使用中或交接处理期间上报故障。');
            END IF;
        END IF;
        INSERT INTO resource_faults(laboratory_id,equipment_id,reservation_id,description,reporter)
        VALUES(target_lab,target_device,linked_booking,btrim(data->>'description'),actor) RETURNING * INTO report;
        INSERT INTO fault_events(fault_id,action,actor,details) VALUES(report.id,'report',actor,jsonb_build_object('description',report.description));
        RETURN jsonb_build_object('http_status',201,'fault',fault_details(report.id,p_role,p_user));
    END IF;
    SELECT * INTO report FROM resource_faults WHERE id=p_fault FOR UPDATE;
    is_reporter := report.reporter->>'role'=p_role AND report.reporter->>'id'=p_user::TEXT;
    IF NOT can_manage AND NOT is_reporter THEN RETURN jsonb_build_object('http_status',404,'message','未找到本人的该故障记录。'); END IF;
    IF operation='overview' THEN RETURN jsonb_build_object('http_status',200,'fault',fault_details(p_fault,p_role,p_user)); END IF;
    IF report.status='archived' THEN
        RETURN jsonb_build_object('http_status',409,'message','故障已归档，仅可查看。再次发生请重新上报。');
    END IF;
    IF operation='attachment' THEN
        IF NOT is_reporter THEN RETURN jsonb_build_object('http_status',403,'message','仅上报人可补充故障照片。'); END IF;
        IF report.status<>'reported' THEN RETURN jsonb_build_object('http_status',409,'message','故障已核实，不能再补充照片。'); END IF;
        IF jsonb_typeof(data->'name') IS DISTINCT FROM 'string' OR btrim(data->>'name')='' OR length(data->>'name')>255 OR
            COALESCE(data->>'content_type','') NOT IN ('image/png','image/jpeg') OR
            jsonb_typeof(data->'data_base64') IS DISTINCT FROM 'string' OR length(data->>'data_base64')>6990508 OR
            data->>'data_base64' !~ '^[A-Za-z0-9+/]+={0,2}$' THEN
            RETURN jsonb_build_object('http_status',400,'message','请上传不超过 5 MiB 的 PNG 或 JPEG 并填写文件名。');
        END IF;
        content := decode(data->>'data_base64','base64');
        IF octet_length(content) NOT BETWEEN 1 AND 5242880 OR
            (data->>'content_type'='image/png' AND substring(content FROM 1 FOR 8)<>decode('89504e470d0a1a0a','hex')) OR
            (data->>'content_type'='image/jpeg' AND substring(content FROM 1 FOR 3)<>decode('ffd8ff','hex')) THEN
            RETURN jsonb_build_object('http_status',400,'message','照片格式或大小无效。');
        END IF;
        IF (SELECT count(*) FROM fault_attachments WHERE fault_id=p_fault)>=20 THEN
            RETURN jsonb_build_object('http_status',409,'message','每项故障最多上传 20 张照片。');
        END IF;
        INSERT INTO fault_attachments(fault_id,name,content_type,content) VALUES(p_fault,btrim(data->>'name'),data->>'content_type',content) RETURNING id INTO attachment_id;
        UPDATE resource_faults SET revision=revision+1 WHERE id=p_fault;
        INSERT INTO fault_events(fault_id,action,actor,details) VALUES(p_fault,'attachment',actor,jsonb_build_object('attachment_id',attachment_id::TEXT));
        RETURN jsonb_build_object('http_status',201,'fault',fault_details(p_fault,p_role,p_user));
    END IF;
    IF NOT can_manage THEN RETURN jsonb_build_object('http_status',403,'message','仅所属实验室管理员可以处理故障及维修。'); END IF;
    IF operation='impact' THEN
        IF report.status<>'reported' THEN RETURN jsonb_build_object('http_status',409,'message','故障已核实，请读取处理结果。'); END IF;
        RETURN jsonb_build_object('http_status',200,'revision',report.revision,
            'resource_status',CASE WHEN target_device IS NULL THEN (SELECT status FROM laboratories WHERE id=target_lab)
                ELSE (SELECT status FROM equipment WHERE id=target_device) END,'impact',fault_impact_preview(p_fault));
    END IF;
    IF jsonb_typeof(data->'revision') IS DISTINCT FROM 'number' OR data->>'revision' !~ '^[0-9]+$' THEN
        RETURN jsonb_build_object('http_status',400,'message','请提供当前故障版本。');
    END IF;
    IF data->'revision'<>to_jsonb(report.revision) THEN RETURN jsonb_build_object('http_status',409,'message','故障记录已更新，请重新读取。'); END IF;
    observed_at := clock_timestamp();
    IF operation='verify' THEN
        IF report.status<>'reported' THEN RETURN jsonb_build_object('http_status',409,'message','故障已核实，请读取原结果。'); END IF;
        decision := data->>'decision';
        IF COALESCE(decision,'') NOT IN ('dismiss','disable') OR jsonb_typeof(data->'opinion') IS DISTINCT FROM 'string' OR
            btrim(data->>'opinion')='' OR length(data->>'opinion')>5000 THEN
            RETURN jsonb_build_object('http_status',400,'message','请选择核实结论并填写 1—5000 字符的意见。');
        END IF;
        IF decision='disable' THEN
            impact := fault_impact_preview(p_fault);
            resource_state := CASE WHEN target_device IS NULL THEN (SELECT status FROM laboratories WHERE id=target_lab)
                ELSE (SELECT status FROM equipment WHERE id=target_device) END;
            IF jsonb_typeof(data->'cancel_reservation_ids') IS DISTINCT FROM 'array' OR
                jsonb_typeof(data->'retain_reservation_ids') IS DISTINCT FROM 'array' OR jsonb_typeof(data->'resource_status') IS DISTINCT FROM 'string' THEN
                RETURN jsonb_build_object('http_status',400,'message','请先预览并确认停用影响。');
            END IF;
            IF data->'cancel_reservation_ids'<>impact->'cancel_reservation_ids' OR
                data->'retain_reservation_ids'<>impact->'retain_reservation_ids' OR data->>'resource_status'<>resource_state THEN
                RETURN jsonb_build_object('http_status',409,'message','资源状态或受影响预约已变化，请重新预览并确认。');
            END IF;
            IF target_device IS NULL THEN UPDATE laboratories SET status='disabled' WHERE id=target_lab;
            ELSE UPDATE equipment SET status='disabled' WHERE id=target_device; END IF;
            FOR item IN SELECT value FROM jsonb_array_elements(impact->'cancel_reservation_ids') LOOP
                linked_booking := (item#>>'{}')::BIGINT;
                UPDATE reservations SET status='cancelled',cancellation_source='system',
                    cancellation_reason='故障 #'||p_fault||'：'||btrim(data->>'opinion'),cancelled_at=observed_at WHERE id=linked_booking;
                INSERT INTO fault_reservation_impacts(fault_id,reservation_id,effect) VALUES(p_fault,linked_booking,'cancelled');
            END LOOP;
            FOR item IN SELECT value FROM jsonb_array_elements(impact->'retain_reservation_ids') LOOP
                linked_booking := (item#>>'{}')::BIGINT;
                INSERT INTO fault_reservation_impacts(fault_id,reservation_id,usage_id,effect)
                SELECT p_fault,linked_booking,id,'retained' FROM usage_records WHERE reservation_id=linked_booking;
            END LOOP;
        END IF;
        UPDATE resource_faults SET status=CASE WHEN decision='dismiss' THEN 'dismissed' ELSE 'confirmed' END,
            revision=revision+1,verified_by=actor,verified_at=observed_at,verification_opinion=btrim(data->>'opinion') WHERE id=p_fault;
        INSERT INTO fault_events(fault_id,action,actor,details,recorded_at)
        VALUES(p_fault,CASE WHEN decision='dismiss' THEN 'dismiss' ELSE 'disable' END,actor,
            jsonb_build_object('opinion',btrim(data->>'opinion'))||CASE WHEN decision='disable' THEN
                jsonb_build_object('previous_status',resource_state,'cancel_reservation_ids',impact->'cancel_reservation_ids',
                    'retain_reservation_ids',impact->'retain_reservation_ids') ELSE '{}'::jsonb END,observed_at);
    ELSIF operation IN ('start','archive') THEN
        IF operation='start' AND report.status<>'confirmed' THEN
            RETURN jsonb_build_object('http_status',409,'message','仅已确认的故障可以开始处理。');
        END IF;
        IF operation='archive' AND report.status NOT IN ('resolved','dismissed') THEN
            RETURN jsonb_build_object('http_status',409,'message','仅已解决或核实不成立的故障可以归档。');
        END IF;
        UPDATE resource_faults SET revision=revision+1,
            status=CASE WHEN operation='start' THEN 'processing' ELSE 'archived' END WHERE id=p_fault;
        INSERT INTO fault_events(fault_id,action,actor,details,recorded_at)
        VALUES(p_fault,operation,actor,jsonb_build_object('previous_fault_status',report.status),observed_at);
    ELSIF operation='handling' THEN
        IF report.status NOT IN ('confirmed','processing','pending_review','resolved') THEN RETURN jsonb_build_object('http_status',409,'message','请先核实并停用资源。'); END IF;
        IF jsonb_typeof(data->'reservation_id') IS DISTINCT FROM 'string' OR data->>'reservation_id' !~ '^[1-9][0-9]{0,17}$' OR
            jsonb_typeof(data->'note') IS DISTINCT FROM 'string' OR btrim(data->>'note')='' OR length(data->>'note')>5000 THEN
            RETURN jsonb_build_object('http_status',400,'message','请提供受影响预约及 1—5000 字符的线下处置情况。');
        END IF;
        linked_booking := (data->>'reservation_id')::BIGINT;
        UPDATE fault_reservation_impacts SET handling_note=btrim(data->>'note'),handled_by=actor,handled_at=observed_at
        WHERE fault_id=p_fault AND reservation_id=linked_booking AND effect='retained';
        IF NOT FOUND THEN RETURN jsonb_build_object('http_status',404,'message','未找到该故障保留的使用记录。'); END IF;
        UPDATE resource_faults SET revision=revision+1 WHERE id=p_fault;
        INSERT INTO fault_events(fault_id,reservation_id,action,actor,details,recorded_at)
        VALUES(p_fault,linked_booking,'handling',actor,jsonb_build_object('note',btrim(data->>'note')),observed_at);
    ELSIF operation IN ('repair','repair-review') THEN
        resource_state := CASE WHEN target_device IS NULL THEN
            (SELECT status FROM laboratories WHERE id=target_lab)
            ELSE (SELECT status FROM equipment WHERE id=target_device) END;
        IF report.status NOT IN ('confirmed','processing','pending_review') OR resource_state<>'disabled' THEN
            RETURN jsonb_build_object('http_status',409,'message','仅可处理已确认且资源处于停用状态的故障。');
        END IF;
        SELECT status INTO repair_status FROM fault_repairs WHERE fault_id=p_fault;
        IF operation='repair' THEN
            IF repair_status IN ('pending_review','passed') THEN
                RETURN jsonb_build_object('http_status',409,'message','已有待复查或已通过的维修结果。');
            END IF;
            IF jsonb_typeof(data->'responsible_person') IS DISTINCT FROM 'string' OR
                data->>'responsible_person' !~ '[^[:space:]]' OR length(btrim(data->>'responsible_person'))>200 OR
                jsonb_typeof(data->'result') IS DISTINCT FROM 'string' OR
                data->>'result' !~ '[^[:space:]]' OR length(btrim(data->>'result'))>5000 THEN
                RETURN jsonb_build_object('http_status',400,'message','请填写 1—200 字符的维修责任人及 1—5000 字符的维修结果。');
            END IF;
            INSERT INTO fault_repairs(fault_id,responsible_person,result,status,recorded_by,recorded_at)
            VALUES(p_fault,btrim(data->>'responsible_person'),btrim(data->>'result'),'pending_review',actor,observed_at)
            ON CONFLICT(fault_id) DO UPDATE SET responsible_person=EXCLUDED.responsible_person,
                result=EXCLUDED.result,status='pending_review',recorded_by=actor,recorded_at=observed_at,
                reviewed_by=NULL,reviewed_at=NULL,review_opinion=NULL;
            event_details := jsonb_build_object('responsible_person',btrim(data->>'responsible_person'),
                'result',btrim(data->>'result'));
        ELSE
            IF repair_status IS DISTINCT FROM 'pending_review' THEN
                RETURN jsonb_build_object('http_status',409,'message','请先登记待复查的维修结果。');
            END IF;
            decision := data->>'decision';
            IF COALESCE(decision,'') NOT IN ('pass','fail') OR
                jsonb_typeof(data->'opinion') IS DISTINCT FROM 'string' OR
                data->>'opinion' !~ '[^[:space:]]' OR length(btrim(data->>'opinion'))>5000 THEN
                RETURN jsonb_build_object('http_status',400,'message','请选择复查结论并填写 1—5000 字符的意见。');
            END IF;
            UPDATE fault_repairs SET status=CASE WHEN decision='pass' THEN 'passed' ELSE 'rejected' END,
                reviewed_by=actor,reviewed_at=observed_at,review_opinion=btrim(data->>'opinion')
            WHERE fault_id=p_fault;
            restore_resource := decision='pass' AND NOT EXISTS (
                SELECT 1 FROM resource_faults f
                WHERE f.laboratory_id=target_lab AND f.equipment_id IS NOT DISTINCT FROM target_device
                    AND f.id<>p_fault AND f.status IN ('confirmed','processing','pending_review')
            );
            IF restore_resource THEN
                IF target_device IS NULL THEN
                    UPDATE laboratories SET status='active' WHERE id=target_lab;
                ELSE
                    UPDATE equipment SET status='active' WHERE id=target_device;
                END IF;
            END IF;
            event_details := jsonb_build_object('decision',decision,'opinion',btrim(data->>'opinion'),
                'resource_restored',restore_resource);
        END IF;
        UPDATE resource_faults SET revision=revision+1,status=CASE
            WHEN operation='repair' THEN 'pending_review'
            WHEN decision='pass' THEN 'resolved' ELSE 'processing' END WHERE id=p_fault;
        INSERT INTO fault_events(fault_id,action,actor,details,recorded_at)
        VALUES(p_fault,CASE WHEN operation='repair' THEN 'repair' ELSE 'repair_review' END,
            actor,event_details,observed_at);
    ELSE RETURN jsonb_build_object('http_status',400,'message','未知故障处理操作。'); END IF;
    RETURN jsonb_build_object('http_status',200,'fault',fault_details(p_fault,p_role,p_user));
EXCEPTION WHEN invalid_text_representation OR numeric_value_out_of_range OR invalid_parameter_value THEN
    RETURN jsonb_build_object('http_status',400,'message','请检查故障、资源、预约编号及照片格式。');
END; $$;

CREATE OR REPLACE FUNCTION resource_operating_history(
    p_admin BIGINT, p_lab BIGINT, p_equipment BIGINT, p_from DATE, p_to DATE, p_offset INTEGER
) RETURNS JSONB LANGUAGE plpgsql STABLE AS $$
DECLARE
    result JSONB;
BEGIN
    IF usage_review_person('administrator',p_admin,p_lab) IS NULL THEN
        RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
    END IF;
    IF p_equipment IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM equipment WHERE id=p_equipment AND laboratory_id=p_lab
    ) THEN
        RETURN jsonb_build_object('http_status',404,'message','未找到本实验室设备。');
    END IF;

    WITH resources AS (
        SELECT 'laboratory'::TEXT AS type, id, code, name FROM laboratories WHERE id=p_lab
        UNION ALL
        SELECT 'equipment', id, code, name FROM equipment
        WHERE laboratory_id=p_lab AND (p_equipment IS NULL OR id=p_equipment)
    ), bookings AS (
        SELECT b.*, r.type AS resource_type, r.id AS resource_id,
            jsonb_build_object('role',CASE WHEN b.student_id IS NOT NULL THEN 'student' ELSE 'teacher' END,
                'id',COALESCE(b.student_id,b.local_account_id)::TEXT,
                'name',COALESCE(s.name,a.name),'account',COALESCE(s.campus_id,a.account)) AS owner
        FROM resources r
        JOIN reservations b ON (r.type='laboratory' AND b.laboratory_id=r.id)
                            OR (r.type='equipment' AND b.equipment_id=r.id)
        LEFT JOIN students s ON s.id=b.student_id
        LEFT JOIN local_accounts a ON a.id=b.local_account_id
    ), uses AS (
        SELECT u.*, b.resource_type, b.resource_id
        FROM bookings b JOIN usage_records u ON u.reservation_id=b.id
    ), events AS (
        SELECT 'archive'::TEXT AS kind, h.id AS source_id, h.action, h.recorded_at AS event_at,
            CASE WHEN h.action='equipment' THEN 'equipment' ELSE 'laboratory' END AS resource_type,
            CASE WHEN h.action='equipment' THEN (h.after_data->>'id')::BIGINT ELSE p_lab END AS resource_id,
            NULL::BIGINT AS reservation_id, NULL::BIGINT AS usage_id,
            NULL::BIGINT AS rectification_id, NULL::BIGINT AS fault_id,
            jsonb_build_object('role','administrator','id',a.id::TEXT,'name',a.name,'account',a.account) AS actor,
            jsonb_build_object('before',h.before_data,'after',h.after_data) AS details
        FROM resource_archive_history h JOIN local_accounts a ON a.id=h.actor_id
        WHERE h.laboratory_id=p_lab
          AND (p_equipment IS NULL OR h.action<>'equipment' OR h.after_data->>'id'=p_equipment::TEXT)

        UNION ALL
        SELECT 'reservation', b.id, 'scheduled',
            (b.booking_date+b.start_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai',
            b.resource_type,b.resource_id,b.id,NULL,NULL,NULL,b.owner,
            jsonb_build_object('booking_date',b.booking_date,'start_minute',b.start_minute,'end_minute',b.end_minute,
                'status',b.status,'purpose',b.purpose,'participants',b.participants,
                'cancellation_source',b.cancellation_source,'cancellation_reason',b.cancellation_reason)
        FROM bookings b

        UNION ALL
        SELECT 'reservation',b.id,'cancelled',b.cancelled_at,b.resource_type,b.resource_id,b.id,NULL,NULL,i.fault_id,
            CASE WHEN b.cancellation_source='user' THEN b.owner ELSE COALESCE(b.cancelled_by,f.verified_by) END,
            jsonb_build_object('source',b.cancellation_source,'reason',b.cancellation_reason)
        FROM bookings b
        LEFT JOIN fault_reservation_impacts i ON i.reservation_id=b.id AND i.effect='cancelled'
        LEFT JOIN resource_faults f ON f.id=i.fault_id
        WHERE b.status='cancelled' AND b.cancelled_at IS NOT NULL

        UNION ALL
        SELECT 'usage',u.id,'started',u.started_at,u.resource_type,u.resource_id,u.reservation_id,u.id,NULL,NULL,u.recorded_by,
            jsonb_build_object('recorded_at',to_char(u.recorded_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
                'participants',u.participants,'operators',u.operators)
        FROM uses u

        UNION ALL
        SELECT 'handover',u.id,'submitted',u.submitted_at,u.resource_type,u.resource_id,u.reservation_id,u.id,NULL,NULL,u.submitted_by,
            jsonb_build_object('ended_at',to_char(u.ended_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
                'end_checks',u.end_checks)
        FROM uses u WHERE u.submitted_at IS NOT NULL

        UNION ALL
        SELECT CASE WHEN h.action='accept' THEN 'acceptance' ELSE 'rectification' END,h.id,h.action,h.recorded_at,
            u.resource_type,u.resource_id,u.reservation_id,u.id,h.rectification_id,NULL,h.actor,
            h.details || CASE WHEN issue.id IS NULL THEN '{}'::JSONB
                ELSE jsonb_build_object('description',issue.description) END
            || CASE WHEN h.action='recheck_pass' THEN
                jsonb_build_object('handover_completed',COALESCE(u.completed_at=h.recorded_at,FALSE)) ELSE '{}'::JSONB END
        FROM uses u JOIN usage_review_events h ON h.usage_id=u.id
        LEFT JOIN usage_rectifications issue ON issue.id=h.rectification_id

        UNION ALL
        SELECT CASE WHEN h.action IN ('repair','repair_review') THEN 'repair' ELSE 'fault' END,h.id,h.action,h.recorded_at,
            CASE WHEN f.equipment_id IS NULL THEN 'laboratory' ELSE 'equipment' END,COALESCE(f.equipment_id,p_lab),
            COALESCE(h.reservation_id,f.reservation_id),u.id,NULL,f.id,h.actor,
            h.details || jsonb_build_object('description',f.description)
        FROM resource_faults f JOIN fault_events h ON h.fault_id=f.id
        LEFT JOIN usage_records u ON u.reservation_id=COALESCE(h.reservation_id,f.reservation_id)
        WHERE f.laboratory_id=p_lab AND (p_equipment IS NULL OR f.equipment_id IS NULL OR f.equipment_id=p_equipment)
    ), page AS (
        SELECT e.* FROM events e
        WHERE (p_from IS NULL OR e.event_at >= (p_from::TIMESTAMP AT TIME ZONE 'Asia/Shanghai'))
          AND (p_to IS NULL OR e.event_at < ((p_to+1)::TIMESTAMP AT TIME ZONE 'Asia/Shanghai'))
        ORDER BY e.event_at DESC,e.kind,e.source_id DESC,e.action
        LIMIT 51 OFFSET p_offset
    ), numbered AS (
        SELECT p.*,row_number() OVER (ORDER BY p.event_at DESC,p.kind,p.source_id DESC,p.action) AS position
        FROM page p
    )
    SELECT jsonb_build_object('http_status',200,'timezone','Asia/Shanghai',
        'next_offset',CASE WHEN count(*)>50 THEN p_offset+50 END,
        'events',COALESCE(jsonb_agg(jsonb_build_object(
            'id',e.kind||':'||e.source_id||':'||e.action,'kind',e.kind,'action',e.action,
            'occurred_at',to_char(e.event_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'),
            'resource',jsonb_build_object('type',e.resource_type,'id',e.resource_id::TEXT,'code',r.code,'name',r.name),
            'reservation_id',e.reservation_id::TEXT,'usage_id',e.usage_id::TEXT,
            'rectification_id',e.rectification_id::TEXT,'fault_id',e.fault_id::TEXT,
            'actor',e.actor,'details',e.details) ORDER BY e.position) FILTER (WHERE e.position<=50),'[]'))
    INTO result
    FROM numbered e JOIN resources r ON r.type=e.resource_type AND r.id=e.resource_id;

    RETURN result;
END; $$;
