BEGIN;

INSERT INTO laboratories(code, name, location, purpose, status) VALUES
    ('DEMO-LAB-A', '基础物理实验室', '实验楼 A 座 201', '开展基础物理教学实验', 'active'),
    ('DEMO-LAB-B', '材料分析实验室', '实验楼 B 座 305', '材料结构与成分分析', 'active'),
    ('DEMO-LAB-C', '光学实验室', '实验楼 A 座 401', '光学测量与成像实验', 'disabled')
ON CONFLICT (code) DO NOTHING;

INSERT INTO equipment(code, name, laboratory_id, purpose, status, qualification_requirement)
SELECT v.code, v.name, l.id, v.purpose, v.status, v.qualification
FROM (VALUES
    ('DEMO-EQ-001', '数字示波器', 'DEMO-LAB-A', '测量电信号波形', 'active', ''),
    ('DEMO-EQ-002', '数字示波器', 'DEMO-LAB-B', '检测材料测试电路信号', 'active', ''),
    ('DEMO-EQ-003', '扫描电子显微镜', 'DEMO-LAB-B', '观察材料表面微观形貌', 'disabled', '须完成电子显微镜培训并获得设备资格'),
    ('DEMO-EQ-004', '激光干涉仪', 'DEMO-LAB-C', '测量光程差与微小位移', 'active', '须完成激光安全培训并获得设备资格')
) AS v(code, name, lab_code, purpose, status, qualification)
JOIN laboratories l ON l.code=v.lab_code
ON CONFLICT (code) DO NOTHING;

INSERT INTO laboratory_openings(laboratory_id, opening_date, start_minute, end_minute)
SELECT l.id, (now() AT TIME ZONE 'Asia/Shanghai')::date + day, 540, 1020
FROM laboratories l CROSS JOIN generate_series(0, 14) AS day
WHERE l.code IN ('DEMO-LAB-A', 'DEMO-LAB-B', 'DEMO-LAB-C')
ON CONFLICT DO NOTHING;

INSERT INTO equipment_openings(equipment_id, opening_date, start_minute, end_minute)
SELECT e.id, (now() AT TIME ZONE 'Asia/Shanghai')::date + day, 540, 1020
FROM equipment e CROSS JOIN generate_series(0, 14) AS day
WHERE e.code IN ('DEMO-EQ-001', 'DEMO-EQ-002', 'DEMO-EQ-003', 'DEMO-EQ-004')
ON CONFLICT DO NOTHING;

COMMIT;
