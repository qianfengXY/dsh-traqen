package org.slf4j;
public interface Logger {
    void info(String message);
    void info(String pattern, Object argument);
    org.slf4j.spi.LoggingEventBuilder atInfo();
}
