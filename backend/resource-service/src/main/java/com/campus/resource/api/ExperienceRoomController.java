package com.campus.resource.api;

import com.campus.common.error.ApiException;
import com.campus.resource.application.ExperienceRoom;
import java.util.Map;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/resources/experience")
@PreAuthorize("hasAuthority('reservation:create') and hasAuthority('resource:rooms:read')")
public class ExperienceRoomController {
    private final ExperienceRoom experience;

    public ExperienceRoomController(ExperienceRoom experience) {
        this.experience = experience;
    }

    @GetMapping
    public ExperienceRoom.Status status() {
        return experience.status();
    }

    @PostMapping("/initialize")
    public ExperienceRoom.Status initialize(@RequestBody(required=false) Map<String,Object> input) {
        if (input != null && !input.isEmpty()) throw new ApiException(400, "INVALID_REQUEST");
        return experience.initialize();
    }
}
