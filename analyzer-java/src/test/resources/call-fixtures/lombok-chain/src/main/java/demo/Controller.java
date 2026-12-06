package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    private Dto dto;
    private LongDto inherited;
    private Plain plain;
    private Fluent fluent;
    private Prefixed prefixed;
    private UnknownChain unknown;
    private UnknownOption unsupported;
    private Service service;
    @org.springframework.web.bind.annotation.GetMapping("/lombok-chain")
    public void run() {
        service.load(dto.getId());
        service.load(dto.getName());
        service.accept(dto.setId(1L).setName("x"));
        service.load(dto.setId(2L).getId());
        service.acceptBase(inherited.setId(3L));
        service.load(inherited.setId(4L).getId());
        plain.setId(5L);
        service.load(plain.getId());
        service.accept(plain.setId(6L));
        dto.setMissing(1L);
        dto.setId("wrong");
        dto.setId(unknownValue);
        fluent.getId();
        prefixed.getId();
        unknown.setId(1L);
        unsupported.getId();
        dto.setId("bad").getId();
        service.accept(dto.setFixed(7L));
        service.load(inner.setId(8L).getId());
    }
    private Outer.Inner inner;
}
