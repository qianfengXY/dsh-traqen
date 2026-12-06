package demo;
public interface Mixed {
    default void g() { Body.fromDefaultG(); }
}
