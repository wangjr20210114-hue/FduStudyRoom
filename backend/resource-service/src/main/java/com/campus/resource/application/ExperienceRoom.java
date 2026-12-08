package com.campus.resource.application;

import com.campus.common.error.ApiException;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class ExperienceRoom {
    private static final UUID ROOM = UUID.fromString("6b809f5d-184d-4d3c-a0a8-328192fb92c0");
    private static final UUID INITIALIZATION = UUID.fromString("6593beb9-cf8f-4bf2-9015-26aaa1e58841");
    private static final int SEATS = 8;
    private final ResourceStore store;
    private final ResourceCatalogue catalogue;

    public ExperienceRoom(ResourceStore store, ResourceCatalogue catalogue) {
        this.store = store;
        this.catalogue = catalogue;
    }

    public record Status(boolean initialized, UUID roomId, String roomName, int enabledSeats, boolean bookingEnabled) {}

    public Status status() {
        return store.transaction(() -> inspect(checkedRoom()));
    }

    public Status initialize() {
        return store.transaction(() -> {
            var room = checkedRoom();
            var status = inspect(room);
            if (status.initialized()) return status;
            int seats = store.db.queryForObject("SELECT count(*) FROM resource.seats WHERE room_id=?", Integer.class, ROOM);
            if (!status.bookingEnabled() || ResourceStore.number(room, "capacity") < SEATS || seats != 0) {
                throw new ApiException(409, "EXPERIENCE_SETUP_CONFLICT");
            }
            for (int n = 1; n <= SEATS; n++) {
                catalogue.saveSeat(ROOM, null, Map.of("code", "EXP-0" + n, "socketType", n <= 4 ? "FIXED" : "NONE", "enabled", true));
            }
            var result = ResourceStore.map("roomId", ROOM, "seats", SEATS);
            store.event(INITIALIZATION, "EXPERIENCE", ROOM, 1, "INITIALIZE", ROOM,
                    store.fingerprint(result), result, store.now(), false);
            return inspect(room);
        });
    }

    private Map<String, Object> checkedRoom() {
        var room = store.room(ROOM, true);
        if (!"studyroom-demo:v1".equals(room.get("externalCode"))) {
            throw new ApiException(409, "EXPERIENCE_SETUP_CONFLICT");
        }
        return room;
    }

    private Status inspect(Map<String, Object> room) {
        int enabled = store.db.queryForObject(
                "SELECT count(*) FROM resource.seats WHERE room_id=? AND enabled", Integer.class, ROOM);
        boolean bookable = ResourceStore.bool(room, "enabled", false) && ResourceStore.bool(room, "bookingEnabled", false);
        return new Status(store.operation(INITIALIZATION) != null, ROOM, ResourceStore.text(room,"name"), enabled, bookable);
    }
}
