-- Only this dedicated practice room can be initialized from experience settings.
WITH added AS (
    INSERT INTO resource.rooms
        (id, code, name, campus, building, external_code, capacity, open_time, close_time, booking_enabled)
    VALUES ('6b809f5d-184d-4d3c-a0a8-328192fb92c0', 'EXP-101', '预约体验室', '体验校区', '体验教学楼',
            'studyroom-demo:v1', 8, time '00:00', time '00:00', true)
    ON CONFLICT DO NOTHING
    RETURNING *
)
INSERT INTO resource.resource_operations
    (operation_id, source_module, source_id, source_version, kind, room_id, fingerprint, snapshot, applied_at)
SELECT gen_random_uuid(), 'ADMIN', id, version, 'ROOM', id, repeat('0',64),
       jsonb_build_object('id',id,'code',code,'name',name,'campus',campus,'building',building,
                          'capacity',capacity,'departmentCode',department_code,'openTime',open_time,
                          'closeTime',close_time,'enabled',enabled,'bookingEnabled',booking_enabled,'version',version),
       created_at
FROM added;
