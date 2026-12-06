package demo;
@lombok.Data
@lombok.experimental.Accessors(chain = true)
public class GenericDto<T> {
    private T id;
}
