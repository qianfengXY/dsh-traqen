package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class Duplicate {
    @GetMapping({"dup/", "//dup//"}) void first() {}
    @GetMapping("/dup") void second() {}
}
