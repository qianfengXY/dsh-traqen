package demo.renamed;
import lombok.extern.slf4j.Slf4j;
@Slf4j
public class Renamed {
    public void run() {
        audit.info("renamed");
        this.audit.info("instance");
        log.info("not the configured name");
        Renamed.audit.info("not static");
    }
}
