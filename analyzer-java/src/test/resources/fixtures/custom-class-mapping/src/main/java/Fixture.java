package demo;
import java.lang.annotation.*;
import org.springframework.web.bind.annotation.*;
@Target(ElementType.TYPE)
@Retention(RetentionPolicy.RUNTIME)
@RequestMapping("/custom")
@interface MyBase {}
@RestController
@MyBase
class C {
    @GetMapping("/x")
    public String x() { return ""; }
}
