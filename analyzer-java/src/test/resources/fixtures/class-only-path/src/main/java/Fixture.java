package fixture;
import org.springframework.web.bind.annotation.*;
import static org.springframework.web.bind.annotation.RequestMethod.*;
@RestController
@RequestMapping(path = "/only/", method = {GET, POST})
class ClassOnly {
    @RequestMapping void inherited() {}
    @GetMapping void composed() {}
}
