package fixture;
@org.springframework.web.bind.annotation.RestController
class Qualified {
    @org.springframework.web.bind.annotation.GetMapping("//中文//{名称}//") void unicode() {}
}
