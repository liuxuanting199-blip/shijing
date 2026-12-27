package cn.shijing.team;
import static cn.shijing.team.Team.*;
import java.util.*;
import java.security.*;
import javax.crypto.*;
import javax.crypto.spec.PBEKeySpec;
import jakarta.servlet.http.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.boot.*;

record Actor(String username,String kind,String shop,int rev){
    void require(String... roles){if(!List.of(roles).contains(kind))throw denied();}
}

@RestController
@RequestMapping("/api")
public class Accounts implements ApplicationRunner {
    final JdbcTemplate db;
    final TransactionTemplate tx;
    Accounts(JdbcTemplate db,TransactionTemplate tx){this.db=db;this.tx=tx;}
    static final SecureRandom random=new SecureRandom();
    static String hash(String pass,String previous){
        try{
            byte[] salt=new byte[16];
            if(previous==null) random.nextBytes(salt); else salt=Base64.getDecoder().decode(previous.split(":")[0]);
            var spec=new PBEKeySpec(pass.toCharArray(),salt,600000,256);
            byte[] key=SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();
            spec.clearPassword();
            return Base64.getEncoder().encodeToString(salt)+":"+Base64.getEncoder().encodeToString(key);
        }catch(GeneralSecurityException e){throw new IllegalStateException(e);}
    }
    static boolean valid(String pass,String expected){
        return MessageDigest.isEqual(hash(pass,expected).getBytes(),expected.getBytes());
    }
    void log(String shop,String actor,String subject,String action){
        db.update("insert into activity(shop,actor,subject,action,detail,created) values(?,?,?,?,'{}',?)",shop,actor,subject,action,now());
    }
    static String password(String pass){
        if(pass==null||pass.length()<12||pass.length()>100||pass.isBlank())throw bad("密码长度应为 12 至 100 位");
        return pass;
    }
    void add(String username,String pass,String shop,String kind){
        if(!username.matches("[A-Za-z0-9_.-]{3,40}"))throw bad("账号需要 3 至 40 个英文、数字、点或短横线");
        db.update("insert into users(id,username,shop,kind,passhash) values(?,?,?,?,?)",id(),username,shop,kind,hash(password(pass),null));
    }
    void create(String name,String owner,String pass,int initial){
        String shop=id();
        db.update("insert into shops(id,name,points) values(?,?,?)",shop,name,initial);
        add(owner,pass,shop,"owner");
        if(initial>0)db.update("insert into ledger(shop,kind,ref,delta,balance,actor,created) values(?,'grant',?,?,?,'system',?)",shop,shop,initial,initial,now());
        log(shop,"ops",owner,"createShop");
    }
    public void run(ApplicationArguments args){
        tx.executeWithoutResult(t->{
            if(db.queryForObject("select count(*) from users",Integer.class)!=0)return;
            add("ops",System.getenv("OPS_PASS"),null,"ops");
            create("留白商店","owner",System.getenv("OWNER_PASS"),100);
            String shop=db.queryForObject("select shop from users where username='owner'",String.class);
            add("editor",System.getenv("EDITOR_PASS"),shop,"editor");
            add("reviewer",System.getenv("REVIEW_PASS"),shop,"reviewer");
        });
    }
    static ResponseStatusException expired(){return new ResponseStatusException(HttpStatus.UNAUTHORIZED,"请先登录");}
    Actor user(HttpServletRequest r){
        var s=r.getSession(false);
        if(s==null||!(s.getAttribute("who") instanceof Actor a))throw expired();
        if(db.queryForObject("select count(*) from users where username=? and rev=? and active=1",Integer.class,a.username(),a.rev())!=1)throw expired();
        return a;
    }
    @PostMapping("/login") Map<String,?> login(@RequestBody Map<String,String> in,HttpServletRequest r){
        String login=field(in,"username",40);
        String pass=Objects.toString(in.get("password"),"");
        if(pass.length()>100)throw bad("密码过长");
        var rows=db.queryForList("select * from users where username=?",login);
        var fail=new ResponseStatusException(HttpStatus.UNAUTHORIZED,"账号或密码有误，连续失败请 5 分钟后重试");
        if(rows.isEmpty())throw fail;
        var row=rows.get(0);
        if(((Number)row.get("blocked")).longValue()>now())throw fail;
        if(!valid(pass,(String)row.get("passhash"))){
            db.update("update users set blocked=if(failures>=4,?,0),failures=mod(failures+1,5) where username=?",now()+300000,login);
            throw fail;
        }
        if(db.update("update users set failures=0,blocked=0 where username=? and active=1 and rev=?",login,row.get("rev"))!=1)throw fail;
        if(r.getSession(false)!=null)r.getSession().invalidate();
        Actor a=new Actor((String)row.get("username"),(String)row.get("kind"),(String)row.get("shop"),(int)row.get("rev"));
        r.getSession(true).setAttribute("who",a);
        log(a.shop(),a.username(),a.username(),"login");
        return me(r);
    }
    @PostMapping("/logout") void logout(HttpServletRequest r){if(r.getSession(false)!=null)r.getSession().invalidate();}
    @GetMapping("/me") Map<String,?> me(HttpServletRequest r){
        Actor a=user(r);
        return Map.of("demo","true".equals(System.getenv("SJ_INTERVIEW")),"user",a,"shop",a.shop()==null?Map.of():db.queryForMap("select * from shops where id=?",a.shop()));
    }
    @PostMapping("/password") @Transactional void change(@RequestBody Map<String,String> m,HttpServletRequest r){
        Actor a=user(r);
        String h=db.queryForObject("select passhash from users where username=?",String.class,a.username());
        if(!valid(field(m,"current",100),h))throw bad("当前密码错误");
        if(db.update("update users set rev=rev+1,passhash=? where username=? and rev=?",hash(password(m.get("password")),null),a.username(),a.rev())!=1)throw conflict("请重新登录");
        log(a.shop(),a.username(),a.username(),"passwordChanged");r.getSession().invalidate();
    }
    @GetMapping("/members") List<?> members(HttpServletRequest r){
        Actor a=user(r);a.require("owner");
        return db.queryForList("select username,kind,active+0 as enabled,rev from users where shop=? order by username",a.shop());
    }
    @PostMapping("/members") @Transactional void member(@RequestBody Map<String,String> m,HttpServletRequest r){
        Actor a=user(r);a.require("owner");
        String name=field(m,"username",40), kind=field(m,"kind",15);
        if(!Set.of("editor","reviewer").contains(kind))throw denied();
        if(!m.containsKey("rev"))add(name,m.get("password"),a.shop(),kind);
        else if(db.update("update users set kind=?,active=?,rev=rev+1 where shop=? and username=? and kind<>'owner' and rev=?",kind,number(m,"enabled",0,1),a.shop(),name,number(m,"rev",1,Integer.MAX_VALUE))!=1)throw conflict("成员记录已变化");
        log(a.shop(),a.username(),name,"member."+kind+"."+m.getOrDefault("enabled","1"));
    }
    @PostMapping("/shops") @Transactional void shop(@RequestBody Map<String,String> m,HttpServletRequest r){
        user(r).require("ops");
        create(field(m,"name",50),field(m,"username",40),m.get("password"),0);
    }
}
