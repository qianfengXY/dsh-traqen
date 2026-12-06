package fixture;
import org.springframework.web.bind.annotation.*;
import static org.springframework.web.bind.annotation.RequestMethod.GET;
import static org.springframework.web.bind.annotation.RequestMethod.POST;
@RestController
@RequestMapping(path = "/inherit", method = {GET, POST})
class InheritedMethods {
    @RequestMapping("/default") void inherited() {}
    @RequestMapping(path = "/override", method = RequestMethod.PUT) void overridden() {}
    @GetMapping("/composed") void composed() {}
}
