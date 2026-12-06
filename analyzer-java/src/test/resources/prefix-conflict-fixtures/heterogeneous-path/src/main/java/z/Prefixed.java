package sample.controller.admin;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
class Prefixed {
    @GetMapping("/x")
    void prefixed() {}
}
