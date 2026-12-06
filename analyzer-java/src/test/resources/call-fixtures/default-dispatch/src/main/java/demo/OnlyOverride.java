package demo;
public interface OnlyOverride {
    default void f() { Body.fromDefaultF(); }
}
