package fixture;
import example.RestController;
import example.GetMapping;
@RestController
class ForeignController {
    @GetMapping("/foreign-controller") void ignored() {}
}
