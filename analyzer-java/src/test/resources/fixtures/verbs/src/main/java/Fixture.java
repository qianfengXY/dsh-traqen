package fixture;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.*;
@Controller
class Verbs {
    @GetMapping("/get") void get() {}
    @PostMapping(path = "/post") void post() {}
    @PutMapping("/put") void put() {}
    @DeleteMapping("/delete") void delete() {}
    @PatchMapping("/patch") void patch() {}
    @RequestMapping("/any") void any() {}
    @RequestMapping(value = "/explicit", method = {RequestMethod.HEAD, RequestMethod.OPTIONS, RequestMethod.TRACE}) void explicit() {}
}
