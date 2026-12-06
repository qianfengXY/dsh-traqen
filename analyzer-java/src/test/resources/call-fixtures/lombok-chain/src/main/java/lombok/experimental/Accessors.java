package lombok.experimental;
public @interface Accessors {
    boolean chain() default false;
    boolean fluent() default false;
    String[] prefix() default {};
    boolean makeFinal() default false;
}
