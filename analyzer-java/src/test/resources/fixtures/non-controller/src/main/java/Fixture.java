package fixture;
import org.springframework.web.bind.annotation.*;
@RequestMapping("/ignored")
class NotAController {
    @GetMapping("/also-ignored") void ignored() {}
}
