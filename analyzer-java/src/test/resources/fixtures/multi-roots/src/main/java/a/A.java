package fixture;
import org.springframework.web.bind.annotation.*;
@RestController
class A {
    @GetMapping("/a") void method() {}
}
