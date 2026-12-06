package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    private Single single;
    private Multi multi;
    private Absent absent;
    private Child child;
    private Worker worker;
    @org.springframework.web.bind.annotation.GetMapping("/dispatch")
    public void dispatch() {
        this.local();
        implicit();
        Utility.ping();
        child.inherited();
        overloaded("x");
        overloaded(1);
        single.work();
        multi.work();
        absent.work();
        System.currentTimeMillis();
        worker.run();
    }
    void local() { }
    void implicit() { }
    void overloaded(String value) { }
    void overloaded(int value) { }
}
