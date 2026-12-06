package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class Unresolved {
    @GetMapping(Routes.PATH) void constant() {}
    @GetMapping("/prefix" + Routes.SUFFIX) void concatenation() {}
    @GetMapping("${prefix}/items") void placeholder() {}
}
