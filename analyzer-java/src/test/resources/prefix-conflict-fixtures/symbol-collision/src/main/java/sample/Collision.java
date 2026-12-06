package sample;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
class Collision {
    @GetMapping("/first")
    void same(List<String> value) {}
    @GetMapping("/second")
    void same(List<Integer> value) {}
}
