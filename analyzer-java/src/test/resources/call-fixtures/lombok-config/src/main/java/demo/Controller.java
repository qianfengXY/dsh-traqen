package demo;
import org.springframework.web.bind.annotation.*;
@RestController
public class Controller {
    @GetMapping("/lombok-config") public void run() {
        Dto<Long> root = new Dto<>();
        accept(root.setId(1L).setId(2L));
        acceptLong(root.setId(3L).getId());
        demo.child.Dto child = new demo.child.Dto();
        child.setId(1L);
        accept(child.setId(2L));
        demo.stop.Dto stop = new demo.stop.Dto();
        stop.setId(1L);
        accept(stop.setId(2L));
        Explicit explicit = new Explicit();
        explicit.setId(1L);
        accept(explicit.setId(2L));
        demo.fluent.Dto fluent = new demo.fluent.Dto();
        fluent.getId();
        demo.prefix.Dto prefixed = new demo.prefix.Dto();
        prefixed.getId();
        new demo.fluent.Plain().getId();
    }
    void accept(Dto<Long> dto) { }
    void acceptLong(Long value) { }
}
