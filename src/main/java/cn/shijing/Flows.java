package cn.shijing;

import static cn.shijing.Catalog.*;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import java.util.*;
import java.util.concurrent.*;
import org.slf4j.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Durable envelopes in H2, one ordered worker, resumable LangGraph threads in Python. */
@RestController
@RequestMapping("/api/flows")
public class Flows {
    private static final Logger log=LoggerFactory.getLogger(Flows.class);
    private final JdbcTemplate db;
    private final Catalog catalog;
    private final Workspace workspace;
    private final TransactionTemplate tx;
    private final ObjectMapper json;
    private final ExecutorService agent=Executors.newSingleThreadExecutor();
    Flows(JdbcTemplate db,Catalog catalog,Workspace workspace,TransactionTemplate tx,ObjectMapper json){
        this.db=db;this.catalog=catalog;this.workspace=workspace;this.tx=tx;this.json=json;
    }

    @PostConstruct void recover(){
        db.update("update flows set state='failed' where state='running'");
    }
    @PreDestroy void stop(){agent.shutdownNow();}

    private ObjectNode get(String id){
        return db.query("select * from flows where id=?",(rs,i)->{
            var o=json.createObjectNode().put("id",id).put("state",rs.getString("state"))
                .put("sku",rs.getString("sku")).put("rev",rs.getInt("rev"))
                .put("changed",rs.getTimestamp("changed").getTime());
            o.set("command",catalog.parse(rs.getString("command_json")));
            o.set("result",catalog.parse(rs.getString("result_json")));
            return o;
        },id).stream().findFirst().orElseThrow(()->new ResponseStatusException(HttpStatus.NOT_FOUND,"任务不存在"));
    }

    @GetMapping List<Map<String,Object>> list(){
        return db.query("select id,sku,state,rev,original,changed from flows order by changed desc limit 100",
          (rs,i)->Map.of("id",rs.getString("id"),"sku",rs.getString("sku"),"state",rs.getString("state"),
            "brief",catalog.parse(rs.getString("original")).path("brief").asText(),"rev",rs.getInt("rev"),
            "changed",rs.getTimestamp("changed").getTime()));
    }

    @GetMapping("/{id}") ObjectNode inspect(@PathVariable String id){
        var result=get(id);
        var cmd=result.path("command");
        try {
            if(!catalog.snapshot(result.path("sku").asText()).equals(cmd.path("snapshot")))
                result.put("stale","商品、规格或素材已变化，请按最新资料重新匹配");
        }catch(ResponseStatusException ex){result.put("stale",ex.getReason());}
        db.queryForList("select id from movies where flow_id=?",String.class,id).stream().findFirst().ifPresent(movieId->{
            var movie=workspace.task(movieId);
            result.set("movie",json.valueToTree(movie));
            try{catalog.allowMovie(id,movie.plan());}
            catch(ResponseStatusException ex){result.put("blocked",ex.getReason());}
        });
        return result;
    }

    private void capacity(){
        if(db.queryForObject("select count(*) from flows where state='running'",Integer.class)>=6)
            throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,"创作队列已满，请稍后再试");
    }

    @PostMapping @ResponseStatus(HttpStatus.ACCEPTED)
    synchronized ObjectNode begin(@RequestHeader("Idempotency-Key") String key,@RequestBody ObjectNode in){
        if(!key.matches("[a-zA-Z0-9_-]{12,60}")||in.toString().length()>2048)throw invalid("无效的任务或请求编号");
        var old=db.queryForList("select id,original from flows where request_key=?",key);
        if(!old.isEmpty()){
            var id=(String)old.get(0).get("ID");
            var raw=db.queryForObject("select original from flows where id=?",String.class,id);
            if(!catalog.parse(raw).equals(in))throw conflict("提交编号已用于其他内容");
            return inspect(id);
        }
        var sku=field(in,"sku",32);
        var id=uid();
        var cmd=json.createObjectNode().put("action","start").put("turn",1)
            .put("brief",field(in,"brief",200)).put("music",bool(in,"music"))
            .put("mode",in.path("mode").asText("ai"));
        if(!Set.of("ai","manual").contains(cmd.path("mode").asText()))throw invalid("模式无效");
        if(in.has("timing")){
            var timing=in.get("timing");
            if(!timing.isArray()||timing.size()!=4)throw invalid("需要四段镜头");
            int duration=0;
            for(var seconds:timing){
                if(!seconds.isInt()||seconds.asInt()<2||seconds.asInt()>9)throw invalid("每镜 2 至 9 秒");
                duration+=seconds.asInt();
            }
            if(duration!=15)throw invalid("四镜合计应为 15 秒");
            cmd.set("timing",timing);
        }
        cmd.set("snapshot",catalog.snapshot(sku));
        capacity();
        tx.executeWithoutResult(t->{
            db.update("insert into flows(id,request_key,sku,state,rev,original,command_json,result_json) values(?,?,?,'running',1,?,?,'{}')",
                id,key,sku,in.toString(),cmd.toString());
            catalog.audit(id,"start",in);
        });
        agent.execute(()->run(id,cmd));
        return inspect(id);
    }

    @PostMapping("/{id}") @ResponseStatus(HttpStatus.ACCEPTED)
    synchronized ObjectNode resume(@PathVariable String id,@RequestBody ObjectNode in)throws Exception{
        ObjectNode run=get(id);
        int rev=run.get("rev").asInt();
        if(rev!=in.path("rev").asInt(-1)||in.toString().length()>4096)throw conflict("任务已更新，请刷新后再提交");
        String state=run.get("state").asText(), action=field(in,"action",16);
        ObjectNode cmd=(ObjectNode)run.get("command");
        if(state.equals("approved")&&action.equals("render")){
            var movie=workspace.schedule("flow:"+id,run.at("/result/plan"),id);
            if(movie.state().equals("failed"))workspace.retry(movie);
            return inspect(id);
        }
        boolean retry=state.equals("failed")&&action.equals("retry");
        if(!retry&&!Set.of("missing","review").contains(state))throw conflict("当前状态不允许此操作");
        if(!retry){
            if(!Set.of("refresh","approve","rewrite","cancel").contains(action))throw invalid("操作无效");
            if(state.equals("missing")&&!Set.of("refresh","cancel").contains(action))throw conflict("请先补齐素材");
            cmd.put("action",action).put("turn",cmd.path("turn").asInt()+1);
            cmd.remove(List.of("plan","note","locked"));
            if(!action.equals("cancel")){
                var live=catalog.snapshot(run.get("sku").asText());
                if(!action.equals("refresh")&&!live.equals(cmd.path("snapshot")))throw conflict("资料已变更，须重新匹配");
                cmd.set("snapshot",live);
            }
            if(action.equals("rewrite")){
                if(cmd.path("turn").asInt()>12)throw conflict("本次创作已达 12 轮，请新建任务");
                cmd.put("note",field(in,"note",160));
                if(in.has("locked")){
                    var locked=in.path("locked");
                    if(!locked.isArray()||locked.size()>3)throw invalid("至少保留一个可重写的镜头");
                    Set<Integer> seen=new HashSet<>();
                    for(var index:locked)
                        if(!index.isInt()||index.asInt()<0||index.asInt()>3||!seen.add(index.asInt()))
                            throw invalid("锁定的镜头编号无效");
                    cmd.set("locked",locked);
                    if(!locked.isEmpty()&&!in.has("plan"))throw invalid("锁定镜头时请提交当前分镜");
                }
            }
            if(action.equals("approve")||action.equals("rewrite")&&in.has("plan")){
                if(action.equals("approve")&&!bool(in,"confirmed"))throw invalid("请先核实图片、授权与文案");
                var checked=workspace.send("/check",in.path("plan"));
                catalog.allowPlan(cmd.path("snapshot"),checked);
                var proposed=run.at("/result/plan");
                if(!proposed.path("style").equals(checked.path("style"))||!proposed.path("name").equals(checked.path("name")))throw conflict("商品名称不匹配");
                for(int i=0;i<4;i++){
                    var shot=checked.at("/shots/"+i);
                    boolean found=false;
                    for(var option:run.at("/result/choices/"+i+"/options"))
                        if(shot.path("asset").equals(option.path("asset")))found=true;
                    if(!found)throw conflict("请选择本次检索返回的候选图");
                    if(!shot.path("seconds").equals(proposed.at("/shots/"+i+"/seconds")))throw conflict("不允许变更模板时长");
                    if(!shot.path("detail").equals(proposed.path("shots").get(i).path("detail")))
                        throw conflict("卖点依据已变化，请更新商品资料");
                }
                cmd.put("music",checked.path("music").asBoolean());
                cmd.set("plan",checked);
            }
        }
        capacity();
        tx.executeWithoutResult(t->{
            int n=db.update("update flows set state='running',rev=rev+1,changed=current_timestamp,command_json=? where id=? and rev=?",
                cmd.toString(),id,rev);
            if(n!=1)throw conflict("其他窗口已提交");
            catalog.audit(id,action,in);
        });
        agent.execute(()->run(id,cmd));
        return inspect(id);
    }

    private void run(String id,ObjectNode cmd){
        JsonNode result;
        try{
            result=workspace.send("/flow/"+id,cmd);
            String phase=result.path("phase").asText();
            if(!Set.of("missing","review","approved","cancelled").contains(phase))throw invalid("引擎状态异常");
            if(phase.equals("approved")&&!cmd.path("plan").equals(result.get("plan")))throw conflict("审核稿与渲染稿不一致");
            tx.executeWithoutResult(t->{
                db.update("update flows set result_json=?,state=?,changed=current_timestamp where id=?",result.toString(),phase,id);
                catalog.audit(id,phase,result);
            });
        }catch(Exception ex){
            log.warn("Workflow {} interrupted",id,ex);
            db.update("update flows set state='failed',changed=current_timestamp where id=?",id);
            return;
        }
        if(result.path("phase").asText().equals("approved")){
            try{workspace.schedule("flow:"+id,result.get("plan"),id);}
            catch(Exception ex){log.warn("Approved movie {} not queued",id,ex);}
        }
    }
}
