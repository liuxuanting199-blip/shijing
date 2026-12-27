package cn.shijing.team;
import static cn.shijing.team.Team.*;
import java.net.*;
import java.net.http.*;
import java.time.Duration;
import java.io.*;
import java.util.*;
import jakarta.servlet.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;

@RestController
@RequestMapping("/api")
public class Pipeline{
    private final HttpClient client=HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(4)).build();
    private final Accounts auth;
    Pipeline(Accounts a){auth=a;}
    @GetMapping({"/board","/board/{id}","/catalog","/catalog/audit/{id}","/flows","/flows/{id}","/video/{id}","/images/{id}","/health","/routes","/social/files/{file}","/releases","/releases/{id}/ledger","/cash"})
    void get(HttpServletRequest r,HttpServletResponse s)throws Exception{forward(r,s,null);}
    @PostMapping({"/handoff/{id}","/catalog/products","/catalog/skus","/catalog/media","/flows","/flows/{id}","/vision","/match","/scene","/still","/social/{op:list|read|save|preview|write|export|status|link|recipes}","/releases","/releases/{id}","/cash","/cash/{id}","/allocate"})
    void post(HttpServletRequest r,HttpServletResponse s)throws Exception{
        byte[] body=r.getInputStream().readNBytes(64001);
        if(body.length>64000)throw bad("请求过大");
        forward(r,s,body);
    }
    @PostMapping({"/images","/social/media","/reference"})
    void upload(HttpServletRequest r,HttpServletResponse s,@RequestParam("file") MultipartFile file)throws Exception{
        forward(r,s,file.getBytes());
    }
    void forward(HttpServletRequest r,HttpServletResponse s,byte[] body)throws Exception{
        var a=auth.user(r);
        String path=r.getRequestURI().substring(4);
        if(!path.matches("/[A-Za-z0-9/_-]{1,96}")&&!path.matches("/social/files/[a-f0-9]{32}[.](mp4|zip)"))throw denied();
        if(path.equals("/cash")||path.startsWith("/cash/"))a.require("owner","ops");
        else a.require("owner","editor","reviewer");
        if(path.startsWith("/social/")||path.equals("/reference"))a.require("owner","editor");
        if(path.equals("/reference")&&"true".equals(r.getParameter("vision")))path+="?vision=true";
        var req=HttpRequest.newBuilder(URI.create("http://engine:8000"+path))
          .header("X-Engine-Key",System.getenv("SJ_TOKEN")).header("X-Shop",Objects.toString(a.shop(),"-"))
          .header("X-Actor",a.username()).header("X-Role",a.kind()).timeout(Duration.ofSeconds(360));
        if(body!=null){
            req.header("Content-Type",(path.equals("/images")||path.equals("/social/media")||path.startsWith("/reference"))?"application/octet-stream":"application/json");
            if(path.equals("/flows"))req.header("Idempotency-Key",key(r.getHeader("Idempotency-Key")));
            req.POST(HttpRequest.BodyPublishers.ofByteArray(body));
        }
        if(r.getHeader("Range")!=null&&(path.startsWith("/video/")||path.startsWith("/social/files/")))req.header("Range",r.getHeader("Range"));
        try{
            var response=client.send(req.build(),HttpResponse.BodyHandlers.ofInputStream());
            try(var stream=response.body()){
                s.setStatus(response.statusCode());
                for(String h:List.of("Content-Type","Content-Length","Content-Range","Accept-Ranges"))
                    response.headers().firstValue(h).ifPresent(v->s.setHeader(h,v));
                stream.transferTo(s.getOutputStream());
            }
        }catch(IOException ex){
            if(!s.isCommitted())throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"生产服务暂不可用");
        }
    }
}
