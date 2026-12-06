package fixture;
import org.springframework.web.bind.annotation.*;
class Parent {
    @GetMapping("/inherited") void inherited() {}
}
@RestController
class Child extends Parent {
    @GetMapping("/direct") void direct() {}
}
