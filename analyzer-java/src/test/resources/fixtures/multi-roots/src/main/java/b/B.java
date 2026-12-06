package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class B {
    @PostMapping("/b") void method() {}
}
