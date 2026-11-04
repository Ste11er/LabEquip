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
