package demo;
@lombok.Data
@lombok.experimental.Accessors(chain = true)
public class Dto {
    private Long id;
    private String name;
    @lombok.experimental.Accessors(chain = false)
    private Long fixed;
}
