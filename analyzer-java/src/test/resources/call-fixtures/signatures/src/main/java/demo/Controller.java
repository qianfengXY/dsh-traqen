package demo;
import a.Token;
import java.util.List;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    @org.springframework.web.bind.annotation.GetMapping("/a")
    public void same(Token value) { }
    @org.springframework.web.bind.annotation.GetMapping("/b")
    public void same(b.Token value) { }
    @org.springframework.web.bind.annotation.GetMapping("/arrays")
    public void arrays(Token[] values, List<String> names, String... labels) { }
    @org.springframework.web.bind.annotation.GetMapping("/fallback")
    public void fallback(Missing value) { }
}
