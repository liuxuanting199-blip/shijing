package cn.shijing;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import jakarta.annotation.PostConstruct;
import java.nio.file.*;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/catalog")
public class Catalog {
    private final JdbcTemplate db;
    private final ObjectMapper mapper;
    private final Path home;
    static final List<String> ANGLES=List.of("场景","细节","功能","主图");

    Catalog(JdbcTemplate db,ObjectMapper mapper,@Value("${SJ_HOME:./data}") String root){
        this.db=db; this.mapper=mapper; home=Path.of(root).toAbsolutePath().normalize();
    }

    static String uid(){return UUID.randomUUID().toString().replace("-","");}
    static ResponseStatusException invalid(String reason){return new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,reason);}
    static ResponseStatusException conflict(String reason){return new ResponseStatusException(HttpStatus.CONFLICT,reason);}
    static String field(JsonNode input,String name,int max){
        var node=input.path(name);
        String s=node.asText("").strip();
        if(!node.isTextual()||s.isEmpty()||s.codePointCount(0,s.length())>max||s.chars().anyMatch(Character::isISOControl))
            throw invalid("请检查必填字段、长度或换行符");
        return s;
    }
    static boolean bool(JsonNode input,String name){
        if(!input.path(name).isBoolean()) throw invalid("状态无效");
        return input.path(name).booleanValue();
    }
    JsonNode parse(String s){
        try{return mapper.readTree(s);}catch(Exception ex){throw new IllegalStateException(ex);}
    }
    void audit(String id,String action,JsonNode what){
        db.update("insert into audit_log(subject,action_name,detail) values(?,?,?)",id,action,what.toString());
    }

    @PostConstruct
    void seed(){
        if(db.queryForObject("select count(*) from products",Integer.class)!=0)return;
        db.update("insert into products(id,name,brand) values('tote','通勤托特包','LENTO')");
        db.update("insert into skus(id,product,code,color,spec,facts) values('oat','tote','LENTO-OAT-S','燕麦白','小号','燕麦白帆布｜焦糖色提手｜可收纳手账、耳机和钥匙｜通勤上肩搭配')");
        db.update("insert into skus(id,product,code,color,spec,facts) values('black','tote','LENTO-BLK-L','曜石黑','大号','曜石黑通勤托特包｜大号')");
        List<String> tags=List.of("通勤 街拍 上肩 日光","车线 焦糖色提手 帆布纹理","包内 收纳 手账 耳机 钥匙","正面 定妆 燕麦白");
        for(int i=0;i<4;i++) db.update("insert into media(id,sku,asset,angle,tags,rights,source) values(?,?,?,?,?,'ok','内置原创演示图，仅供本机试用')","initial"+i,"oat","demo"+(i+1),ANGLES.get(i),tags.get(i));
    }

    private List<ObjectNode> rows(String sql,Object... args) {
        return db.query(sql,(rs,n)->{
            var row=mapper.createObjectNode();
            for(int c=1;c<=rs.getMetaData().getColumnCount();c++){
                String k=rs.getMetaData().getColumnLabel(c).toLowerCase(Locale.ROOT);
                Object v=rs.getObject(c);
                if(v instanceof java.sql.Date d)row.put(k,d.toLocalDate().toString());
                else row.set(k,mapper.valueToTree(v));
            }
            return row;
        },args);
    }
    private ObjectNode one(String sql,String id){
        return rows(sql,id).stream().findFirst().orElseThrow(()->new ResponseStatusException(HttpStatus.NOT_FOUND,"记录不存在"));
    }
    private List<ObjectNode> media(String sku){
        String sql="select id,sku,asset,angle,tags,rights,source,expires,rev from media ";
        var items=sku==null?rows(sql+"order by created desc,id"):rows(sql+"where sku=? order by id",sku);
        for(var m:items){
            String reason=switch(m.path("rights").asText()){
                case "ok" -> ""; case "pending" -> "待确认"; default -> "已撤销";
            };
            if(reason.isEmpty()&&!m.path("expires").isNull() && LocalDate.parse(m.get("expires").asText()).isBefore(LocalDate.now())) reason="已过期";
            if(reason.isEmpty()&&!Files.isRegularFile(home.resolve("images/"+m.get("asset").asText()+".jpg")))reason="原图缺失";
            m.put("usable",reason.isEmpty()).put("reason",reason);
        }
        return items;
    }
    @GetMapping
    @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public Map<String,?> list(){
        return Map.of("products",rows("select id,name,brand,active,rev from products order by created desc,id"),
        "skus",rows("select id,product,code,color,spec,facts,active,rev from skus order by created desc,id"),
        "media",media(null));
    }
    @GetMapping("/audit/{id}")
    List<Map<String,Object>> events(@PathVariable String id){
        return db.query("select * from audit_log where subject=? order by seq desc limit 100",
            (rs,n)->Map.of("action",rs.getString("action_name"),"time",rs.getTimestamp("created").getTime(),"detail",parse(rs.getString("detail"))),id);
    }
    @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public ObjectNode snapshot(String id){
        var sku=one("select id,product,code,color,spec,facts,active,rev from skus where id=?",id);
        var product=one("select id,name,brand,active,rev from products where id=?",sku.get("product").asText());
        if(!sku.get("active").asBoolean()||!product.get("active").asBoolean())throw conflict("商品或 SKU 已停用");
        var snapshot=mapper.createObjectNode();
        snapshot.set("product",product);
        snapshot.set("sku",sku);
        snapshot.set("materials",mapper.valueToTree(media(id)));
        return snapshot;
    }
    public void allowPlan(JsonNode snapshot,JsonNode plan){
        if(plan.path("shots").size()!=4||!plan.path("brand").equals(snapshot.at("/product/brand")))
            throw conflict("分镜与商品不一致");
        Set<String> used=new HashSet<>();
        int i=0;
        for(JsonNode shot:plan.get("shots")){
            String angle=ANGLES.get(i++),asset=shot.path("asset").asText();
            boolean allowed=false;
            for(JsonNode m:snapshot.path("materials")){
                if(asset.equals(m.path("asset").asText()) && m.path("usable").asBoolean() && angle.equals(m.path("angle").asText()))allowed=true;
            }
            if(!allowed||!used.add(asset))throw conflict("素材授权、镜头或 SKU 不匹配");
        }
    }
    public void checkFree(JsonNode plan) {
        for(JsonNode shot:plan.path("shots")){
            String id=shot.path("asset").asText();
            if(id.matches("demo[1-4]")){
                boolean usable=media("oat").stream().anyMatch(m->id.equals(m.path("asset").asText())&&m.path("usable").asBoolean());
                if(!usable)throw conflict("演示图授权失效");
                continue;
            }
            if(db.queryForObject("select count(*) from media where asset=?",Integer.class,id)>0)
                throw conflict("此图已纳入 SKU 管理，请从资产中心发起创作");
        }
    }
    public void allowMovie(String flowId,JsonNode plan) {
        if(flowId==null){checkFree(plan);return;}
        var cmd=db.queryForObject("select command_json from flows where id=?",String.class,flowId);
        JsonNode then=parse(cmd).path("snapshot");
        var now=snapshot(then.at("/sku/id").asText());
        if(!then.path("sku").equals(now.path("sku"))||!then.path("product").equals(now.path("product")))
            throw conflict("商品信息已修改，请按当前资料重新确认生成");
        allowPlan(now,plan);
        for(var shot:plan.path("shots")){
            boolean unchanged=false;
            for(var old:then.path("materials")){
                if(!old.path("asset").equals(shot.path("asset")))continue;
                for(var m:now.path("materials"))if(m.equals(old))unchanged=true;
            }
            if(!unchanged)throw conflict("关联素材已变更，需重新确认");
        }
    }
    @PostMapping("/{kind}")
    @Transactional
    public Map<String,Object> save(@PathVariable String kind,@RequestBody JsonNode in){
        boolean add=!in.hasNonNull("id");
        String id=add?uid():field(in,"id",32);
        int rev=add?0:in.path("rev").asInt(-1);
        int count;
        try {
            switch(kind){
                case "products" -> {
                    String name=field(in,"name",36),brand=field(in,"brand",16);
                    boolean active=bool(in,"active");
                    count=add?db.update("insert into products(id,name,brand,active) values(?,?,?,?)",id,name,brand,active):
                        db.update("update products set name=?,brand=?,active=?,rev=rev+1 where id=? and rev=?",name,brand,active,id,rev);
                }
                case "skus" -> {
                    String product=field(in,"product",32),code=field(in,"code",40).toUpperCase(Locale.ROOT);
                    if(!code.matches("[A-Z0-9][A-Z0-9._-]{0,39}"))throw invalid("编码需以字母或数字开头，可包含点、横线、下划线");
                    String color=field(in,"color",20),spec=field(in,"spec",28),facts=field(in,"facts",400);
                    var lines=Arrays.stream(facts.split("[|｜；;。]")).map(String::strip).filter(v->!v.isBlank()).toList();
                    if(lines.isEmpty()||lines.size()>10||lines.stream().anyMatch(v->v.codePointCount(0,v.length())>28))
                        throw invalid("请填写 1 至 10 条卖点，每条最多 28 字");
                    facts=String.join("｜",lines);
                    boolean active=bool(in,"active");
                    one("select id from products where id=?",product);
                    count=add?db.update("insert into skus(id,product,code,color,spec,facts,active) values(?,?,?,?,?,?,?)",id,product,code,color,spec,facts,active):
                        db.update("update skus set code=?,color=?,spec=?,facts=?,active=?,rev=rev+1 where id=? and rev=? and product=?",code,color,spec,facts,active,id,rev,product);
                }
                case "media" -> {
                    String sku=field(in,"sku",32),asset=field(in,"asset",64),angle=field(in,"angle",10),tags=field(in,"tags",160),rights=field(in,"rights",12),source=field(in,"source",100);
                    one("select id from skus where id=?",sku);
                    if(!ANGLES.contains(angle)||!Set.of("pending","ok","revoked").contains(rights))throw invalid("未知镜头类型或授权状态");
                    if(!(asset.matches("[a-f0-9]{64}")||(!add&&asset.matches("demo[1-4]")))||!Files.isRegularFile(home.resolve("images/"+asset+".jpg")))throw invalid("请先上传商品图片");
                    String date=in.path("expires").asText("");
                    LocalDate expires=null;
                    if(!date.isBlank())try{expires=LocalDate.parse(date);}catch(java.time.DateTimeException ex){throw invalid("授权日期无效");}
                    count=add?db.update("insert into media(id,sku,asset,angle,tags,rights,source,expires) values(?,?,?,?,?,?,?,?)",id,sku,asset,angle,tags,rights,source,expires):
                        db.update("update media set angle=?,tags=?,rights=?,source=?,expires=?,rev=rev+1 where id=? and rev=? and sku=? and asset=?",angle,tags,rights,source,expires,id,rev,sku,asset);
                }
                default -> throw invalid("未知操作");
            }
        }catch(DuplicateKeyException ex){
            throw conflict("media".equals(kind)?"这张原图已归档，请在原 SKU 编辑":"SKU 编码或同款颜色与规格重复");
        }
        if(count!=1)throw conflict("记录已变化或归属不符，请刷新后再操作");
        audit(id,kind+(add?".created":".updated"),in);
        return Map.of("id",id,"rev",rev+1);
    }
}

@RestControllerAdvice
class Messages {
    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<Map<String,String>> reason(ResponseStatusException ex){
        return ResponseEntity.status(ex.getStatusCode()).body(Map.of("message",Objects.toString(ex.getReason(),"")));
    }
}
