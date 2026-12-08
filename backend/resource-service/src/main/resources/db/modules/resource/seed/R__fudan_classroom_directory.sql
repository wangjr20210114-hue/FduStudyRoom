-- Classroom names: Fudan University General Affairs Office, verified 2026-12-08.
-- https://zongwuchu.fudan.edu.cn/39412/list.htm
-- Initial capacities: Fudan's May 2018 classroom inventory, pp. 274-276.
-- https://fao.fudan.edu.cn/_upload/article/files/e1/06/a1dea84c42df91e10fbbe62265d5/303bc623-c1b6-4562-a8d8-3965842964b0.pdf#page=274
-- The Jiangwan inventory calls Zhihua Building "B": https://cce.fudan.edu.cn/d4/63/c14261a775267/page.htm
-- 08:00/22:00 are the existing application's registration defaults. Booking stays off.
-- General Affairs lists 3101, 3104 and 3105 as backup rooms.
WITH directory(code, campus, building, room_no, capacity) AS (
    VALUES
        ('FDU-HD-3101', '邯郸校区', '第三教学楼', '3101', 112),
        ('FDU-HD-3104', '邯郸校区', '第三教学楼', '3104', 62),
        ('FDU-HD-3105', '邯郸校区', '第三教学楼', '3105', 62),
        ('FDU-HD-3106', '邯郸校区', '第三教学楼', '3106', 139),
        ('FDU-HD-3109', '邯郸校区', '第三教学楼', '3109', 216),
        ('FDU-FL-2201', '枫林校区', '第二教学楼', '2201', 186),
        ('FDU-FL-2202', '枫林校区', '第二教学楼', '2202', 68),
        ('FDU-ZJ-2304', '张江校区', '第二教学楼', '2304', 134),
        ('FDU-ZJ-2306', '张江校区', '第二教学楼', '2306', 324),
        ('FDU-JW-101',  '江湾校区', '智华楼', '101', 188),
        ('FDU-JW-102',  '江湾校区', '智华楼', '102', 99)
), added AS (
    INSERT INTO resource.rooms
        (code, name, campus, building, external_code, capacity, open_time, close_time, booking_enabled)
    SELECT d.code, d.building || ' ' || d.room_no, d.campus, d.building, 'fdu-zw:' || d.room_no,
           d.capacity, time '08:00', time '22:00', false
    FROM directory d
    WHERE NOT EXISTS (
        SELECT 1 FROM resource.rooms r
        WHERE r.campus = d.campus AND r.building = d.building
          AND (r.external_code = d.room_no OR r.code = d.room_no OR
               replace(r.name, ' ', '') IN (d.room_no, d.room_no || '教室',
                                            d.building || d.room_no, d.building || d.room_no || '教室'))
    )
    ON CONFLICT DO NOTHING
    RETURNING *
)
INSERT INTO resource.resource_operations
    (operation_id, source_module, source_id, source_version, kind, room_id, fingerprint, snapshot, applied_at)
SELECT gen_random_uuid(), 'ADMIN', id, version, 'ROOM', id, repeat('0',64),
       jsonb_build_object('id', id, 'code', code, 'name', name, 'campus', campus, 'building', building,
                          'capacity', capacity, 'departmentCode', department_code, 'openTime', open_time,
                          'closeTime', close_time, 'bookingEnabled', booking_enabled, 'enabled', enabled,
                          'version', version, 'externalCode', external_code),
       created_at
FROM added;
