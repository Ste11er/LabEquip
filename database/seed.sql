BEGIN;

INSERT INTO laboratories(code, name, location, purpose, status) VALUES
    ('DEMO-LAB-A', '基础物理实验室', '实验楼 A 座 201', '开展基础物理教学实验', 'active'),
    ('DEMO-LAB-B', '材料分析实验室', '实验楼 B 座 305', '材料结构与成分分析', 'active'),
    ('DEMO-LAB-C', '光学实验室', '实验楼 A 座 401', '光学测量与成像实验', 'disabled')
ON CONFLICT (code) DO NOTHING;

INSERT INTO equipment(code, name, laboratory_id, purpose, status)
SELECT v.code, v.name, l.id, v.purpose, v.status
FROM (VALUES
    ('DEMO-EQ-001', '数字示波器', 'DEMO-LAB-A', '测量电信号波形', 'active'),
    ('DEMO-EQ-002', '数字示波器', 'DEMO-LAB-B', '检测材料测试电路信号', 'active'),
    ('DEMO-EQ-003', '扫描电子显微镜', 'DEMO-LAB-B', '观察材料表面微观形貌', 'disabled'),
    ('DEMO-EQ-004', '激光干涉仪', 'DEMO-LAB-C', '测量光程差与微小位移', 'active')
) AS v(code, name, lab_code, purpose, status)
JOIN laboratories l ON l.code=v.lab_code
ON CONFLICT (code) DO NOTHING;

COMMIT;
