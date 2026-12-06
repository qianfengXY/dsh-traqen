package sample.web;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;
@Controller
class Declared {
    @GetMapping("/p/x")
    void declared() {}
}
