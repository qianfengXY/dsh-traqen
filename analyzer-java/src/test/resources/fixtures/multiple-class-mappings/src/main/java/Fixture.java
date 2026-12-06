package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/one")
@RequestMapping("/two")
class ClassMultiple {
    @GetMapping("/child") void method() {}
}
