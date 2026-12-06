package demo;
import aliases.String;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    @org.springframework.web.bind.annotation.GetMapping("/collision/short")
    public void same(String value) { }
    @org.springframework.web.bind.annotation.GetMapping("/collision/fqn")
    public void same(aliases.String value) { }
    @org.springframework.web.bind.annotation.GetMapping("/collision/jdk")
    public void same(java.lang.String value) { }
}
