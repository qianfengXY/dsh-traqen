package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping(value = {"/api/", "//v2//"})
class Cartesian {
    @GetMapping(path = {"list/", "/{id}//"})
    void list() {}
}
