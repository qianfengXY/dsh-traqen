package demo;
@lombok.experimental.Accessors(chain = true)
public class Outer {
    @lombok.Data
    public static class Inner {
        private Long id;
    }
}
