package demo;
@org.springframework.web.bind.annotation.RestController
public class Controller {
    private GoodMapper good;
    private SuperMapper inherited;
    private RawMapper raw;
    private NoTableMapper noTable;
    private ExpressionMapper expression;
    private Entity entity;
    @org.springframework.web.bind.annotation.GetMapping("/mappers")
    public void run() {
        read();
        insert();
        update();
        delete();
        unknown();
        defaultCall();
        sql();
        supergeneric();
        raw();
        noTable();
        expression();
    }
    void read() {
        good.selectOne();
        good.existsAny();
        good.countAll();
    }
    void insert() { good.insertOne(entity); }
    void update() { good.updateOne(entity); }
    void delete() { good.deleteOne(); }
    void unknown() { good.touch(); }
    void defaultCall() { good.defaultRead(); }
    void sql() { good.custom(); }
    void supergeneric() { inherited.selectOne(); }
    void raw() { raw.selectOne(); }
    void noTable() { noTable.selectOne(); }
    void expression() { expression.selectOne(); }
}
