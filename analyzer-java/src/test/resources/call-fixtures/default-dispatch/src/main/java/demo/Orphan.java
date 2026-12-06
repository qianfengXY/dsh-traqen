package demo;
public interface Orphan {
    default void h() { Body.fromOrphanH(); }
}
