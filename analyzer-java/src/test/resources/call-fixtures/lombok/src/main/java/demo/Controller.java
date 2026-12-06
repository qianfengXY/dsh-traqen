package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    private DataBean data;
    private AccessorBean accessor;
    @org.springframework.web.bind.annotation.GetMapping("/lombok")
    public void accessors() {
        data.getName();
        data.setName("ok");
        data.isActive();
        accessor.getCount();
        accessor.setCount(3L);
        data.getMissing();
        data.getName(1);
        data.setName(1);
        data.setName();
        data.isMissing();
    }
}
