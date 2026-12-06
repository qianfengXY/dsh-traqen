package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping(Routes.BASE)
class UnknownBase {
    @GetMapping("/list") void literal() {}
    @PostMapping(Routes.CHILD) void both() {}
}
