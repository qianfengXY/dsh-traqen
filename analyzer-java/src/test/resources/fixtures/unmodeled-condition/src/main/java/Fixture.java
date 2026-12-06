package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class Filtered {
    @RequestMapping(path = "/filtered", method = Routes.VERB, params = "x=1") void filter() {}
}
