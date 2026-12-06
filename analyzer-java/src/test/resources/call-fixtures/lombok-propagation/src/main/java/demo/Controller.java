package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    private Dto dto;
    private Service service;
    @org.springframework.web.bind.annotation.GetMapping("/lombok-propagation")
    public void run() {
        outer(service.load(dto.getId()));
        outer(service.load(dto.getOtherDTO().getId()));
        outer(service.load(dto.getNested().getId()));
        dto.setId("wrong");
        dto.getMissing();
        dto.getId(1);
    }
    void outer(String value) { }
}
