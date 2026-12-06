package fixture;
import org.springframework.web.bind.annotation.*;
class Outer {
    @RestController
    static class Inner {
        @GetMapping void root() {}
    }
    @GetMapping("/not-a-controller") void ignored() {}
}
