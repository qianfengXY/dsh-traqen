package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    private OnlyOverride one;
    private Mixed mixed;
    private Orphan orphan;
    @org.springframework.web.bind.annotation.GetMapping("/default-dispatch")
    public void run() {
        one.f();
        mixed.g();
        orphan.h();
    }
}
