package fixture;
import org.springframework.web.bind.annotation.*;
@interface GetMapping { String value(); }
@RestController
class Shadow {
    @GetMapping("/not-spring") void ignored() {}
}
