package demo;
import lombok.extern.slf4j.Slf4j;
@Slf4j
public class DefaultLog {
    void run() {
        log.info("message");
        log.info("{}", "value");
        log.missing("must stay unresolved");
        log.info(1);
        log.atInfo().log("direct builder");
        ((log.atInfo())).log("parenthesized builder");
    }
}
