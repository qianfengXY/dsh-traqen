package com.baomidou.mybatisplus.core.mapper;
public interface BaseMapper<T> {
    T selectOne();
    boolean existsAny();
    long countAll();
    int insertOne(T entity);
    int updateOne(T entity);
    int deleteOne();
    void touch();
}
