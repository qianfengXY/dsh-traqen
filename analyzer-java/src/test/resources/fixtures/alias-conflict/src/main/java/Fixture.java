package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class Aliases {
    @GetMapping(value = "/value", path = "/path") void method() {}
}
