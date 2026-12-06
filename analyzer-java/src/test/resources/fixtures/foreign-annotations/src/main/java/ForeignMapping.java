package fixture;
import org.springframework.web.bind.annotation.RestController;
import example.GetMapping;
@RestController
class ForeignMapping {
    @GetMapping("/foreign-mapping") void ignored() {}
}
