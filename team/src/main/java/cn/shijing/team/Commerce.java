package cn.shijing.team;
import static cn.shijing.team.Team.*;
import java.util.*;
import jakarta.servlet.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.transaction.annotation.Transactional;

@RestController
@RequestMapping("/api")
public class Commerce {
    final Accounts accounts;
    final JdbcTemplate db;
    Commerce(Accounts accounts,JdbcTemplate db){this.accounts=accounts;this.db=db;}
    @GetMapping("/wallet") Map<String,Object> wallet(HttpServletRequest r){
        Actor a=accounts.user(r);
        boolean ops=a.kind().equals("ops");
        String filter=ops?"":" where shop=?";
        Object[] args=ops?new Object[0]:new Object[]{a.shop()};
        var result=new LinkedHashMap<String,Object>();
        result.put("shops",db.queryForList("select * from shops"+(ops?"":" where id=?"),args));
        result.put("packages",db.queryForList("select id,title,fen,points,active+0 as enabled from packages "+(ops?"":"where active=1 ")+"order by fen"));
        result.put("ledger",db.queryForList("select l.*,coalesce((select username from member_holds h where h.job_id=l.ref),'') as member from ledger l"+filter+" order by seq desc limit 200",args));
        if(!ops)result.put("allowances",db.queryForList("select username,points from allowances where shop=?"+(a.kind().equals("owner")?"":" and username=?"),a.kind().equals("owner")?args:new Object[]{a.shop(),a.username()}));
        if(!ops){
            boolean owner=a.kind().equals("owner");
            String scope=owner?"":" and username=?";
            Object[] params=owner?args:new Object[]{a.shop(),a.username()};
            result.put("memberEvents",db.queryForList(
              "select * from member_events where shop=?"+scope+" order by seq desc limit 150", params));
            result.put("usage",db.queryForMap("""
                select count(*) calls,coalesce(sum(u.tin),0) as tokensIn,coalesce(sum(u.tout),0) as tokensOut
                from jobs j join json_table(j.result,'$.usage[*]' columns(
                 tin bigint path '$.input',tout bigint path '$.output')) as u on true where j.shop=?
                """+(owner?"":" and j.author=?"),params));
        }
        if(!ops&&!a.kind().equals("owner"))return result;
        result.put("orders",db.queryForList("select id,shop,who,title,points,fen,state,refno,created from purchases"+filter+" order by created desc limit 200",args));
        result.put("events",db.queryForList("select actor,subject,action,created,shop from activity"+filter+" order by seq desc limit 100",args));
        if(ops)result.put("stats",db.queryForList("select stage,count(*) as n,sum(charge) as points from jobs group by stage"));
        return result;
    }

    @PostMapping("/packages") @Transactional void pkg(@RequestBody Map<String,String> in,HttpServletRequest r){
        accounts.user(r).require("ops");
        String code;
        if(in.containsKey("id")){
            code=field(in,"id",32);
            db.update("update packages set active=? where id=?",number(in,"enabled",0,1),code);
        }else{
            code=id();
            db.update("insert into packages(id,title,fen,points) values(?,?,?,?)",code,field(in,"title",50),number(in,"fen",1,100000000),number(in,"points",1,1000000));
        }
        accounts.log(null,"ops",code,"package");
    }
    @PostMapping("/budget") @Transactional void limit(@RequestBody Map<String,String> in,HttpServletRequest r){
        Actor a=accounts.user(r);a.require("owner");
        int cap=number(in,"cap",0,10000000);
        if(db.update("update shops set cap=? where id=? and spent+frozen<=?",cap,a.shop(),cap)!=1)throw bad("预算不能低于已用和冻结金额");
        accounts.log(a.shop(),a.username(),a.shop(),"budget."+cap);
    }
    @PostMapping("/orders") @Transactional Map<String,Object> buy(@RequestHeader("Idempotency-Key") String nonce,@RequestBody Map<String,String> in,HttpServletRequest r){
        Actor a=accounts.user(r);a.require("owner");
        String code=field(in,"pkg",32);
        db.queryForMap("select id from shops where id=? for update",a.shop());
        var old=db.queryForList("select * from purchases where shop=? and nonce=?",a.shop(),key(nonce));
        if(!old.isEmpty()){
            if(!old.get(0).get("pkg").equals(code))throw conflict("请求编号冲突");
            return old.get(0);
        }
        String id=id();
        if(db.update("insert into purchases(id,shop,who,pkg,title,points,fen,state,nonce,created) select ?,?,?,id,title,points,fen,'pending',?,? from packages where id=? and active=1",
          id,a.shop(),a.username(),nonce,now(),code)!=1)throw bad("套餐已下架");
        accounts.log(a.shop(),a.username(),id,"ordered");
        return db.queryForMap("select * from purchases where id=?",id);
    }
    @PostMapping("/orders/{id}") @Transactional void close(@PathVariable String id,@RequestBody Map<String,String> in,HttpServletRequest r){
        Actor a=accounts.user(r);a.require("owner","ops");
        boolean ops=a.kind().equals("ops");
        var list=ops?db.queryForList("select * from purchases where id=? for update",id):
            db.queryForList("select * from purchases where id=? and shop=? for update",id,a.shop());
        if(list.isEmpty())throw denied();
        var order=list.get(0);
        String shop=(String)order.get("shop");
        boolean pay="pay".equals(in.get("action"));
        if(pay&&!ops)throw denied();
        if(!pay&&!"cancel".equals(in.get("action")))throw bad("未知操作");
        String ref=pay?field(in,"refno",72):null;
        String state=pay?"paid":"cancelled";
        if(!"pending".equals(order.get("state"))){
            if(state.equals(order.get("state"))&&Objects.equals(ref,order.get("refno")))return;
            throw conflict("订单已处理");
        }
        if(pay){
            if(ref.length()<6||!order.get("fen").equals(number(in,"fen",1,100000000)))throw bad("请核对实收金额和银行流水号");
            db.update("update shops set points=points+? where id=?",order.get("points"),shop);
            db.update("insert into ledger(shop,kind,ref,delta,balance,actor,created) select id,'purchase',?,?,points,?,? from shops where id=?",id,order.get("points"),a.username(),now(),shop);
        }
        db.update("update purchases set state=?,refno=? where id=?",state,ref,id);
        accounts.log(shop,a.username(),id,state);
    }
}
