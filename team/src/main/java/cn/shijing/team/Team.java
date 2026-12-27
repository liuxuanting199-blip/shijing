package cn.shijing.team;

import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.web.filter.OncePerRequestFilter;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import java.io.IOException;
import java.util.*;

@SpringBootApplication
public class Team {
    public static void main(String[] args){SpringApplication.run(Team.class,args);}
    static String id(){return UUID.randomUUID().toString().replace("-","");}
    static long now(){return System.currentTimeMillis();}
    static ResponseStatusException bad(String msg){return new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,msg);}
    static ResponseStatusException conflict(String msg){return new ResponseStatusException(HttpStatus.CONFLICT,msg);}
    static ResponseStatusException denied(){return new ResponseStatusException(HttpStatus.FORBIDDEN,"当前账号没有权限");}
    static String field(Map<String,String> m,String key,int max){
        String v=Objects.toString(m.get(key),"").strip();
        if(v.isBlank()||v.length()>max||v.chars().anyMatch(Character::isISOControl))throw bad("请检查必填字段和长度");
        return v;
    }
    static int number(Map<String,String> m,String k,int min,int max){
        try{int n=Integer.parseInt(m.get(k));if(n>=min&&n<=max)return n;}catch(NumberFormatException ignored){}
        throw bad("数值超出允许范围");
    }
    static String key(String n){
        if(n==null||!n.matches("[A-Za-z0-9_-]{12,64}"))throw bad("缺少提交标识");
        return n;
    }
}
@RestControllerAdvice
class Errors {
    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<?> message(ResponseStatusException e){return ResponseEntity.status(e.getStatusCode()).body(Map.of("message",Objects.toString(e.getReason(),"操作未完成")));}
    @ExceptionHandler(DuplicateKeyException.class)
    ResponseEntity<?> duplicate(){return ResponseEntity.status(409).body(Map.of("message","账号、订单或流水号重复"));}
}
@org.springframework.stereotype.Component
class Boundary extends OncePerRequestFilter{
    protected void doFilterInternal(HttpServletRequest r,HttpServletResponse s,FilterChain chain)throws ServletException,IOException{
        s.setHeader("X-Content-Type-Options","nosniff");
        s.setHeader("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'");
        s.setHeader("Referrer-Policy","no-referrer");
        s.setHeader("Cache-Control","no-store");
        if(r.getLocalPort()==8080){
            if("cross-site".equals(r.getHeader("Sec-Fetch-Site"))||
              !List.of("localhost","127.0.0.1",System.getenv().getOrDefault("SJ_HOST","studio.invalid")).contains(r.getServerName())||
              (!Set.of("GET","HEAD").contains(r.getMethod())&&!"studio".equals(r.getHeader("X-Shijing")))){
                s.sendError(403);return;
            }
        }
        chain.doFilter(r,s);
    }
}
