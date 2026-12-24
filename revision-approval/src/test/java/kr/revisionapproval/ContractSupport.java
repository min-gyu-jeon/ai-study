package kr.revisionapproval;
import kr.revisionapproval.project.ProjectService;
import kr.revisionapproval.approval.ApprovalService;
import kr.revisionapproval.common.ApiException;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.security.test.context.support.WithMockUser;
import java.time.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicReference;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
@SpringBootTest(classes = {
    Application.class, ContractSupport.TimeConfig.class}, properties = {
    "spring.datasource.url=jdbc:h2:mem:contract;MODE=PostgreSQL;DB_CLOSE_DELAY=-1", "app.maker-password=test-password"})
@AutoConfigureMockMvc
abstract class ContractSupport {
    @Autowired ProjectService projects;
    @Autowired ApprovalService approvals;
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    static final AtomicReference<Instant> now = new AtomicReference<>();
    @TestConfiguration
    static class TimeConfig {
        @Bean @Primary Clock testClock() {
            return new Clock() {
                public ZoneId getZone() {
                    return ZoneOffset.UTC;
                }
                public Clock withZone(ZoneId zone) {
                    return Clock.fixed(instant(), zone);
                }
                public Instant instant() {
                    return now.get();
                }
            };
        }
    }
    @BeforeEach void reset() {
        now.set(Instant.parse("2026-01-01T00:00:00Z"));
    }
    long project(int free) {
        return projects.create("studio", "project", "client", free, 100, true).id();
    }
    void add(long id, boolean excluded) {
        projects.add(id, "revision", excluded);
    }
    String link(long id, int seq) {
        return approvals.issue(id, seq).token();
    }
}
