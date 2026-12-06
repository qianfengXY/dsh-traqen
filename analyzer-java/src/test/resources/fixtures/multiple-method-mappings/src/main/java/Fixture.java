package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class Multiple {
    @GetMapping("/multi")
    @PostMapping("/multi")
    void multi() {}
}
