package cn.shijing;

import com.fasterxml.jackson.databind.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;
import java.nio.file.Path;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(properties={"spring.datasource.url=jdbc:h2:mem:unit","SJ_TOKEN=local-test"})
@AutoConfigureMockMvc
class WorkspaceTest {
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate db;
    @Autowired Workspace studio;
    @Autowired ObjectMapper json;
    @BeforeEach void clear(){db.update("delete from movies");}
    @Autowired Catalog catalog;
    @Test void rejectsInvalidTimelineBeforeScheduling() throws Exception {
        for(String timing:java.util.List.of("[2,2,2,2]","[1,4,5,5]","[3,4,4,4.0]","[3,6,6]")){
            mvc.perform(post("/api/flows").header("X-Shijing","studio")
                .header("Idempotency-Key","test-invalid-timing").contentType("application/json")
                .content("{\"sku\":\"oat\",\"brief\":\"test\",\"music\":false,\"timing\":"+timing+"}"))
                .andExpect(status().isUnprocessableEntity());
        }
    }

    @Test void cannotDiscardFactsOrReuseCodes() throws Exception {
        var sku=json.createObjectNode().put("product","tote").put("code","lento-oat-s")
            .put("color","金色").put("spec","大号").put("active",true);
        for(String f:java.util.List.of("｜。","字".repeat(29),"通勤｜".repeat(11))){
            sku.put("facts",f);
            assertEquals(422,assertThrows(ResponseStatusException.class,()->catalog.save("skus",sku)).getStatusCode().value());
        }
        sku.put("facts","手提");
        assertEquals(409,assertThrows(ResponseStatusException.class,()->catalog.save("skus",sku)).getStatusCode().value());
    }
    @Test void rejectsCrossSkuAndWrongAngle() throws Exception {
        var snap=catalog.snapshot("black");
        var demo=json.readTree(Path.of("assets/demo.json").toFile());
        assertThrows(ResponseStatusException.class,()->catalog.allowPlan(snap,demo));
        var node=(com.fasterxml.jackson.databind.node.ObjectNode)demo.at("/shots/0");
        node.put("asset","demo2");
        assertThrows(ResponseStatusException.class,()->catalog.allowPlan(catalog.snapshot("oat"),demo));
    }

    @Test void previewHasRangeSupport() throws Exception {
        mvc.perform(get("/api/video/demo").header("Range","bytes=0-31")).andExpect(status().isPartialContent())
          .andExpect(header().string("Content-Length","32"));
    }
    @Test void disallowForeignWritesAndUnknownMedia() throws Exception {
        mvc.perform(post("/api/copy")).andExpect(status().isForbidden());
        mvc.perform(post("/api/copy").header("X-Shijing","studio").header("Sec-Fetch-Site","cross-site"))
          .andExpect(status().isForbidden());
        mvc.perform(get("/api/images/passwd")).andExpect(status().isNotFound());
        mvc.perform(get("/api/video/unknown")).andExpect(status().isNotFound());
    }
    @Test void deduplicationAndRestart() throws Exception {
        var demo=json.readTree(Path.of("assets/demo.json").toFile());
        db.update("insert into movies(id,request_key,plan,state) values('job','abc',?,'running')",demo.toString());
        assertEquals("job",studio.schedule("abc",demo).id());
        var error=assertThrows(ResponseStatusException.class,()->studio.schedule("abc",json.readTree("{}")));
        assertEquals(409,error.getStatusCode().value());
        studio.recover();
        assertEquals("failed",studio.task("job").state());
    }
}
