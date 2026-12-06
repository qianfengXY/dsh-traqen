package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    @org.springframework.web.bind.annotation.GetMapping("/builder")
    public void run() { consume(Item.builder().name("x").build()); }
    void consume(Item value) {}
    @lombok.Builder static class Item { String name; }
}
