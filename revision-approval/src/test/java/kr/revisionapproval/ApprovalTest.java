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
class ApprovalTest extends ContractSupport {
    @Test void linksAndExpiry() {
        long id = project(0);
        add(id, false);
        String old = link(id, 1), token = link(id, 1);
        assertThatThrownBy(() -> approvals.view(old, false)).isInstanceOf(ApiException.class);
        assertThat(jdbc.queryForObject("select token_hash from revisions where project_id=?",
                String.class,
                id)).isNotEqualTo(token);
        assertThat(approvals.view(token, true).status().name()).isEqualTo("PENDING");
        assertThat(projects.get(id).revisions().getFirst().viewedAt()).isNull();
        now.set(now.get().plus(Duration.ofDays(14)));
        assertThatThrownBy(() -> approvals.view(token,
                false))
                .isInstanceOfSatisfying(ApiException.class,
                e -> assertThat(e.status()).isEqualTo(410));
    }
    @Test void conflictAndApprovedCannotCancel() {
        long id = project(0);
        add(id, false);
        String token = link(id, 1);
        assertThatThrownBy(() -> approvals.decide(token,
                "APPROVE",
                "name",
                "",
                99))
                .isInstanceOfSatisfying(ApiException.class,
                e -> assertThat(e.status()).isEqualTo(409));
        approvals.decide(token, "APPROVE", "name", "", 100);
        assertThatThrownBy(() -> projects.cancel(id, 1)).isInstanceOf(ApiException.class);
    }
    @Test void privacy() throws Exception {
        long id = project(0);
        add(id, false);
        approvals.decide(link(id, 1), "APPROVE", "secret-person", "secret-note", 100);
        add(id, false);
        mvc.perform(get("/api/public/approval").header("X-Approval-Token", link(id, 2)))
        .andExpect(status().isOk()).andExpect(jsonPath("$.id").doesNotExist())
        .andExpect(jsonPath("$.history[0].decidedBy").doesNotExist())
        .andExpect(content().string(org.hamcrest.Matchers.not(org.hamcrest.Matchers.containsString("secret-person"))));
    }
}
