package fixture;
import org.springframework.web.bind.annotation.*;
import java.util.*;
@RestController
class Generic {
    @PostMapping("/typed")
    <T> void typed(List<Map<String, Long>>[] values, Map.Entry<String, Long> entry, String... names) {}
}
