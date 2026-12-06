package demo;
public interface GoodMapper extends cn.iocoder.yudao.framework.mybatis.core.mapper.BaseMapperX<Entity> {
    default Entity defaultRead() {
        return selectOne();
    }
    @org.apache.ibatis.annotations.Select("select * from good_table")
    Entity custom();
}
