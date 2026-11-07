CREATE TABLE IF NOT EXISTS students (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campus_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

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
    ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ;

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
    CHECK (num_nonnulls(student_id, local_account_id) = 1),
    UNIQUE NULLS NOT DISTINCT (equipment_id, category_id, student_id, local_account_id)
);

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

CREATE OR REPLACE FUNCTION book_equipment(
    p_equipment BIGINT, p_role TEXT, p_user BIGINT,
    p_date DATE, p_start INTEGER, p_end INTEGER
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
    IF btrim(device.qualification_requirement)<>'' THEN
        PERFORM 1 FROM equipment_qualifications q
        WHERE (q.equipment_id=device.id OR q.category_id=device.category_id) AND
              ((p_role='student' AND q.student_id=p_user) OR
               (p_role='teacher' AND q.local_account_id=p_user)) FOR SHARE;
        IF NOT FOUND THEN
            RETURN QUERY SELECT 403, '尚未获得该设备或所属类别的使用资格。', NULL::BIGINT; RETURN;
        END IF;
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
    INSERT INTO reservations(equipment_id,student_id,local_account_id,booking_date,start_minute,end_minute)
    VALUES (p_equipment, CASE WHEN p_role='student' THEN p_user END,
            CASE WHEN p_role='teacher' THEN p_user END, p_date,p_start,p_end)
    RETURNING id INTO created_id;
    RETURN QUERY SELECT 201, '预约已确认。', created_id;
EXCEPTION WHEN exclusion_violation THEN
    RETURN QUERY SELECT 409, '预约时段已被占用，请刷新后重新选择。', NULL::BIGINT;
END;
$$;

CREATE OR REPLACE FUNCTION cancel_reservation(
    p_reservation BIGINT, p_role TEXT, p_user BIGINT, p_reason TEXT
) RETURNS TABLE(http_status INTEGER, message TEXT)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    target_lab BIGINT;
    booking reservations%ROWTYPE;
BEGIN
    SELECT COALESCE(b.laboratory_id,e.laboratory_id) INTO target_lab
    FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
    WHERE b.id=p_reservation AND
          ((p_role='student' AND b.student_id=p_user) OR
           (p_role='teacher' AND b.local_account_id=p_user));
    IF NOT FOUND THEN
        RETURN QUERY SELECT 404, '未找到本人的该预约记录。'; RETURN;
    END IF;
    -- Follow the same lock order as booking, then lock the individual reservation.
    PERFORM id FROM laboratories WHERE id=target_lab FOR UPDATE;
    SELECT * INTO booking FROM reservations b
    WHERE b.id=p_reservation AND
          ((p_role='student' AND b.student_id=p_user) OR
           (p_role='teacher' AND b.local_account_id=p_user)) FOR UPDATE;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 404, '未找到本人的该预约记录。'; RETURN;
    END IF;
    IF p_role='student' THEN
        PERFORM id FROM students WHERE id=p_user FOR SHARE;
    ELSIF p_role='teacher' THEN
        PERFORM id FROM local_accounts WHERE id=p_user AND role='teacher' FOR SHARE;
    ELSE
        RETURN QUERY SELECT 403, '仅学生和教师可以取消本人预约。'; RETURN;
    END IF;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 403, '当前身份已失效，请重新登录。'; RETURN;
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
    UPDATE reservations SET status='cancelled', cancellation_source='user',
        cancellation_reason=COALESCE(NULLIF(btrim(p_reason),''),'本人取消预约'),
        cancelled_at=clock_timestamp() WHERE id=booking.id;
    RETURN QUERY SELECT 200, '预约已取消，相关占用已释放。';
END;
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

CREATE OR REPLACE FUNCTION resource_archives(actor BIGINT, lab BIGINT, operation TEXT, data JSONB)
RETURNS JSONB LANGUAGE plpgsql VOLATILE AS $$
DECLARE result JSONB; before_value JSONB; after_value JSONB; target BIGINT; manager JSONB;
BEGIN
    PERFORM l.id FROM laboratories l
    JOIN administrator_labs m ON m.lab_id=l.id JOIN local_accounts a ON a.id=m.account_id
    WHERE l.id=lab AND a.id=actor AND a.role='administrator'
    FOR UPDATE OF l FOR SHARE OF a,m;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('http_status',403,'message','无该实验室管理权限。');
    END IF;
    IF operation='overview' THEN
        SELECT jsonb_build_object(
            'laboratory',to_jsonb(l)||jsonb_build_object('id',l.id::TEXT),
            'equipment',COALESCE((SELECT jsonb_agg(to_jsonb(e)||jsonb_build_object('id',e.id::TEXT,'laboratory_id',e.laboratory_id::TEXT) ORDER BY e.code) FROM equipment e WHERE e.laboratory_id=lab),'[]'),
            'managers',COALESCE((SELECT jsonb_agg(account_id::TEXT ORDER BY account_id) FROM administrator_labs WHERE lab_id=lab),'[]'),
            'administrator_options',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',id::TEXT,'name',name,'account',account) ORDER BY account) FROM local_accounts WHERE role='administrator'),'[]'),
            'history',COALESCE((SELECT jsonb_agg(h ORDER BY h.id DESC) FROM (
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
        IF jsonb_typeof(data->'code') IS DISTINCT FROM 'string' OR btrim(data->>'code')='' OR
           jsonb_typeof(data->'name') IS DISTINCT FROM 'string' OR btrim(data->>'name')='' OR
           jsonb_typeof(data->'model') IS DISTINCT FROM 'string' OR btrim(data->>'model')='' OR
           jsonb_typeof(data->'responsible_person') IS DISTINCT FROM 'string' OR btrim(data->>'responsible_person')='' OR
           jsonb_typeof(data->'purpose') IS DISTINCT FROM 'string' OR btrim(data->>'purpose')='' OR
           jsonb_typeof(data->'qualification_requirement') IS DISTINCT FROM 'string' OR
           NULLIF(data->>'purchased_on','') IS NULL OR NULLIF(data->>'accepted_on','') IS NULL OR
           (data->>'purchased_on')::DATE>(data->>'accepted_on')::DATE THEN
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
        IF jsonb_typeof(data->'ids') IS DISTINCT FROM 'array' THEN RAISE check_violation; END IF;
        FOR manager IN SELECT value FROM jsonb_array_elements(data->'ids') LOOP
            IF jsonb_typeof(manager) IS DISTINCT FROM 'string' OR NOT EXISTS(
                SELECT 1 FROM local_accounts WHERE id::TEXT=manager#>>'{}' AND role='administrator') THEN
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
