package cn.shijing;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api")
public class Workspace {
    private static final Logger LOG=LoggerFactory.getLogger(Workspace.class);
    private static final String ID="[a-f0-9]{32}";
    private final Path home;
    private final JdbcTemplate db;
    private final ObjectMapper mapper;
    private final Catalog catalog;
    private final String engine, secret;
    private final HttpClient http=HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(4)).build();
    private final ExecutorService queue=Executors.newSingleThreadExecutor();

    Workspace(@Value("${SJ_HOME:./data}") String root,
              @Value("${SJ_ENGINE_PORT:18281}") int enginePort,
              @Value("${SJ_TOKEN}") String secret, JdbcTemplate db, ObjectMapper mapper,Catalog catalog) {
        this.catalog=catalog;
        this.home=Path.of(root).toAbsolutePath().normalize();
        this.engine="http://127.0.0.1:"+enginePort;
        this.secret=secret;
        this.db=db;
        this.mapper=mapper;
    }

    @PostConstruct
    void recover() {
        // Single workstation. Only finished files, atomically renamed by the renderer, may be served.
        for(String id:db.queryForList("select id from movies where state in ('queued','running')",String.class))
            change(id,Files.isRegularFile(output(id))?"ready":"failed");
    }

    @PreDestroy void stop(){ queue.shutdownNow(); }

    private Path output(String id){return home.resolve("renders/"+id+".mp4");}

    private JsonNode call(String endpoint,byte[] bytes,boolean image) {
        try {
            var req=HttpRequest.newBuilder(URI.create(engine+endpoint))
                    .timeout(Duration.ofSeconds(endpoint.startsWith("/render")||endpoint.startsWith("/flow/")||endpoint.startsWith("/reference")||endpoint.startsWith("/social")?360:120))
                    .header("X-Engine-Key",secret);
            if(bytes!=null) req.header("Content-Type",image?"application/octet-stream":"application/json")
                    .POST(HttpRequest.BodyPublishers.ofByteArray(bytes));
            var res=http.send(req.build(),HttpResponse.BodyHandlers.ofByteArray());
            if(res.statusCode()>=400) throw new ResponseStatusException(HttpStatus.valueOf(res.statusCode()));
            return mapper.readTree(res.body());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        }
    }

    JsonNode send(String path,JsonNode request) throws IOException {
        byte[] data=mapper.writeValueAsBytes(request);
        if(data.length>(path.startsWith("/flow/")?2097152:8192)) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE);
        return call(path,data,false);
    }

    @PostMapping("/social/{action:list|read|save|preview|write|export|status|link|recipes}")
    JsonNode social(@PathVariable String action,@RequestBody JsonNode input) throws IOException {
        byte[] bytes=mapper.writeValueAsBytes(input);
        if(bytes.length>64000)throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE);
        return call("/social/"+action,bytes,false);
    }
    @PostMapping("/social/media")
    JsonNode socialMedia(@RequestParam("file") MultipartFile file) throws IOException {
        return call("/social/media",file.getBytes(),true);
    }
    @GetMapping("/social/files/{file}")
    ResponseEntity<FileSystemResource> delivery(@PathVariable String file){
        if(!file.matches("[0-9a-f]{32}\\.(mp4|zip)"))throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return resource(home.resolve("social").resolve(file),MediaType.valueOf(file.endsWith(".mp4")?"video/mp4":"application/zip"));
    }

    @GetMapping("/health") JsonNode health(){return call("/health",null,false);}
    @GetMapping("/demo") JsonNode demo() throws IOException {
        return mapper.readTree(Path.of("assets/demo.json").toFile());
    }
    @PostMapping("/preview/{index}")
    JsonNode preview(@PathVariable int index, @RequestBody JsonNode request) throws IOException {
        if(index<0 || index>3) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return send("/preview/"+index,request);
    }

    @PostMapping("/vision") JsonNode vision(@RequestBody JsonNode request)throws IOException {
        return send("/vision",request);
    }
    @PostMapping("/copy") JsonNode copy(@RequestBody JsonNode request) throws IOException {
        return send("/copy",request);
    }
    @PostMapping("/images") JsonNode upload(@RequestParam("file") MultipartFile file) throws IOException {
        if(file.isEmpty()) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return call("/images",file.getBytes(),true);
    }
    @PostMapping("/reference")
    JsonNode analyze(@RequestParam("file") MultipartFile file,
                     @RequestParam(defaultValue="false") boolean vision) throws IOException {
        if(file.isEmpty()) throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY);
        return call("/reference?vision="+vision,file.getBytes(),true);
    }
    @ExceptionHandler(MaxUploadSizeExceededException.class)
    ResponseEntity<Void> sizeError(){return ResponseEntity.status(413).build();}

    @GetMapping("/images/{asset}")
    ResponseEntity<FileSystemResource> image(@PathVariable String asset){
        if(!asset.matches("demo[1-4]|[a-f0-9]{64}")) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return resource(home.resolve("images/"+asset+".jpg"),MediaType.IMAGE_JPEG);
    }

    private ResponseEntity<FileSystemResource> resource(Path path,MediaType type){
        if(!Files.isRegularFile(path)) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return ResponseEntity.ok().contentType(type).cacheControl(CacheControl.noStore())
                .body(new FileSystemResource(path));
    }

    @GetMapping("/video/{id}")
    ResponseEntity<FileSystemResource> video(@PathVariable String id) {
        if(id.equals("demo")) return resource(Path.of("assets/demo.mp4"),MediaType.valueOf("video/mp4"));
        if(!id.matches(ID) || !task(id).state().equals("ready"))
            throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        Movie movie=task(id);
        catalog.allowMovie(movie.flow(),movie.plan());
        return resource(output(id),MediaType.valueOf("video/mp4"));
    }

    record Movie(String id,String state,JsonNode plan,int progress,long created,String flow) {}

    private Movie read(java.sql.ResultSet rs,int n) throws java.sql.SQLException {
        String id=rs.getString("id"), state=rs.getString("state");
        int progress=state.equals("ready")?100:0;
        if(state.equals("running")){
            try {progress=Math.min(99,Integer.parseInt(Files.readString(home.resolve("renders/"+id+".progress"))));}
            catch(IOException|NumberFormatException ignored){ /* Waiting for the first frame group. */ }
        }
        try {
            return new Movie(id,state,mapper.readTree(rs.getString("plan")),progress,rs.getTimestamp("created").getTime(),rs.getString("flow_id"));
        } catch(IOException e){throw new java.sql.SQLException(e);}
    }

    @GetMapping("/movies") List<Movie> history(){
        return db.query("select * from movies order by created desc limit 50",this::read);
    }

    @GetMapping("/movies/{id}") Movie task(@PathVariable String id){
        return db.query("select * from movies where id=?",this::read,id).stream().findFirst()
                .orElseThrow(()->new ResponseStatusException(HttpStatus.NOT_FOUND));
    }

    @PostMapping("/movies") @ResponseStatus(HttpStatus.ACCEPTED)
    Movie submit(@RequestHeader("Idempotency-Key") String key,@RequestBody JsonNode input) throws IOException {
        if(!key.matches("[a-zA-Z0-9_-]{12,60}")) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        catalog.checkFree(input);
        return schedule(key,send("/check",input));
    }

    // A single writer protects the queue limit and idempotency check in the local edition.
    Movie schedule(String key,JsonNode plan) {return schedule(key,plan,null);}
    synchronized Movie schedule(String key,JsonNode plan,String flow) {
        if(flow!=null)catalog.allowMovie(flow,plan);
        var existing=db.query("select * from movies where request_key=?",this::read,key);
        if(!existing.isEmpty()){
            var movie=existing.get(0);
            if(!movie.plan().equals(plan)) throw new ResponseStatusException(HttpStatus.CONFLICT);
            return movie;
        }
        if(db.queryForObject("select count(*) from movies where state in ('queued','running')",Integer.class)>=4)
            throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS);
        String id=UUID.randomUUID().toString().replace("-","");
        db.update("insert into movies(id,request_key,plan,state,flow_id) values(?,?,?,'queued',?)",id,key,plan.toString(),flow);
        queue.execute(()->run(id,plan));
        return task(id);
    }

    synchronized void retry(Movie movie){
        catalog.allowMovie(movie.flow(),movie.plan());
        if(db.update("update movies set state='queued' where state='failed' and id=?",movie.id())==1)
            queue.execute(()->run(movie.id(),movie.plan()));
    }

    private void change(String id,String state) {
        db.update("update movies set state=? where id=?",state,id);
    }

    private void run(String id,JsonNode plan){
        change(id,"running");
        try {
            catalog.allowMovie(task(id).flow(),plan);
            send("/render/"+id,plan);
            if(!Files.isRegularFile(output(id))) throw new IOException("missing movie");
            change(id,"ready");
        } catch(Exception ex){
            LOG.warn("Render failed for {}",id,ex);
            change(id,"failed");
        }
    }
}
