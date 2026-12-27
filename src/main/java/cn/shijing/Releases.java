package cn.shijing;

import static cn.shijing.Catalog.*;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.dao.DuplicateKeyException;

/** Offline, single operator. No platform publication, payment or credit conversion. */
@RestController
@RequestMapping("/api/releases")
public class Releases {
    private final JdbcTemplate db;
    private final Catalog catalog;
    private final Workspace workspace;
    private final ObjectMapper json;
    public Releases(JdbcTemplate db,Catalog catalog,Workspace workspace,ObjectMapper json) {
        this.db=db;this.catalog=catalog;this.workspace=workspace;this.json=json;
    }

    @GetMapping
    List<ObjectNode> list(){
        return db.query("""
            select r.*, f.command_json, f.result_json,
            (select coalesce(sum(cents),0) from proceeds p where p.release_id=r.id) paid
            from releases r join flows f on f.id=r.flow_id order by r.changed desc
            """,(rs,n)->{
                var snap=catalog.parse(rs.getString("command_json")).path("snapshot");
                var res=catalog.parse(rs.getString("result_json"));
                long tokens=0;
                for(var u:res.path("usage"))tokens+=u.path("input").asLong()+u.path("output").asLong();
                return json.createObjectNode().put("id",rs.getString("id"))
                    .put("flow",rs.getString("flow_id")).put("movie",rs.getString("movie_id"))
                    .put("sku",snap.at("/sku/code").asText()).put("name",snap.at("/product/name").asText())
                    .put("edition",rs.getInt("edition")).put("stage",rs.getString("stage"))
                    .put("memo",rs.getString("memo")).put("rev",rs.getInt("rev"))
                    .put("channel",rs.getString("channel")).put("post",rs.getString("post_ref"))
                    .put("tokens",tokens).put("paid",rs.getLong("paid")).put("changed",rs.getTimestamp("changed").getTime());
            });
    }

    @GetMapping("/{id}/ledger")
    List<Map<String,Object>> ledger(@PathVariable String id){
        return db.query("select * from proceeds where release_id=? order by created desc",
            (rs,n)->Map.of("receipt",rs.getString("receipt"),"cents",rs.getLong("cents"),
                       "time",rs.getTimestamp("created").getTime()),id);
    }

    @PostMapping
    @Transactional
    public Map<String,String> submit(@RequestBody JsonNode in){
        String movie=field(in,"movie",32);
        var m=workspace.task(movie);
        String flow=m.flow();
        if(flow==null||!"ready".equals(m.state()))throw conflict("只能提交已完成的商品工作流视频");
        var rows=db.queryForList("select sku from flows where id=? and state='approved'",String.class,flow);
        if(rows.isEmpty())throw conflict("分镜尚未通过");
        String sku=rows.get(0);
        db.queryForObject("select id from skus where id=? for update",String.class,sku);
        catalog.allowMovie(flow,m.plan());
        var existing=db.queryForList("select id from releases where flow_id=?",String.class,flow);
        if(!existing.isEmpty())return Map.of("id",existing.get(0));
        int edition=db.queryForObject("select coalesce(max(edition),0)+1 from releases where sku=?",Integer.class,sku);
        String id=uid();
        db.update("insert into releases(id,flow_id,movie_id,sku,edition,rev,stage,memo) values(?,?,?,?,?,1,'review','')",
                id,flow,movie,sku,edition);
        catalog.audit(id,"submit",json.createObjectNode().put("note","提交成片 V"+edition).put("flow",flow));
        return Map.of("id",id);
    }

    @PostMapping("/{id}")
    @Transactional
    public Map<String,String> act(@PathVariable String id,@RequestBody ObjectNode in){
        var rows=db.queryForList("select * from releases where id=? for update",id);
        if(rows.isEmpty())throw invalid("未找到作品");
        var row=rows.get(0);
        int rev=(int)row.get("REV");
        if(!in.path("rev").isInt()||rev!=in.path("rev").asInt())throw conflict("记录已变更，请刷新");
        String stage=(String)row.get("STAGE"),action=field(in,"action",20);
        String next=switch(stage+"/"+action) {
            case "review/reject" -> "rejected";
            case "review/accept" -> "accepted";
            case "rejected/resubmit" -> "review";
            case "accepted/register" -> "recorded";
            case "recorded/collect" -> "recorded";
            default -> throw conflict("此状态不能执行该操作");
        };
        String memo=(String)row.get("MEMO"),channel=(String)row.get("CHANNEL"),post=(String)row.get("POST_REF");
        if(!action.equals("collect")&&!action.equals("reject")){
            var m=workspace.task((String)row.get("MOVIE_ID"));
            catalog.allowMovie(m.flow(),m.plan());
            workspace.video(m.id());
        }
        var event=json.createObjectNode();
        try{
            switch(action){
                case "accept", "reject", "resubmit" -> {
                    memo=field(in,"note",320);
                    event.put("note",memo);
                }
                case "register" -> {
                    channel=field(in,"channel",40);
                    post=field(in,"post",160);
                    event.put("note",channel+" · "+post);
                }
                case "collect" -> {
                    var amount=in.path("cents");
                    if(!amount.isIntegralNumber()||!amount.canConvertToInt()||amount.asInt()<=0)
                        throw invalid("请填写正确的金额");
                    String receipt=field(in,"receipt",96);
                    db.update("insert into proceeds(id,release_id,receipt,cents) values(?,?,?,?)",uid(),id,receipt,amount.asInt());
                    event.put("note","登记实收 "+amount.asInt()+" 分 · "+receipt);
                }
            }
            db.update("update releases set rev=rev+1,stage=?,memo=?,channel=?,post_ref=?,changed=current_timestamp where id=?",
                       next,memo,channel,post,id);
        }catch(DuplicateKeyException ex){throw conflict("平台作品或收款凭证已登记");}
        catalog.audit(id,action,event);
        return Map.of("id",id,"stage",next);
    }
}
