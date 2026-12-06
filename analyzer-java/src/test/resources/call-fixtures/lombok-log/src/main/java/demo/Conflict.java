package demo;
import lombok.extern.slf4j.Slf4j;
@Slf4j
public class Conflict {
    private String log;
    void run() { log.info("not a logger"); }
}
