package demo;
import org.springframework.web.bind.annotation.*;
@RestController
public class Controller {
    @GetMapping("/lombok-log") public void run() {
        new DefaultLog().run();
        new demo.renamed.Renamed().run();
        new Conflict().run();
    }
}
