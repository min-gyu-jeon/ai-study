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
class DomainTest extends ContractSupport {
    @Test void amountsStayFixedAndExcludedRevisionUsesNoFreeCount() {
        long id = project(1);
        add(id, true);
        add(id, false);
        add(id, false);
        assertThat(projects.get(id).revisions()).extracting(r -> r.amount()).containsExactly(0L, 0L, 100L);
        projects.cancel(id, 2);
        assertThat(projects.get(id).freeUsed()).isZero();
        approvals.decide(link(id, 3), "DECLINE", "name", "", 100);
        add(id, false);
        add(id, false);
        assertThat(projects.get(id).revisions()).extracting(r -> r.amount()).containsExactly(0L, 0L, 100L, 0L, 100L);
        assertThat(projects.get(id).freeUsed()).isEqualTo(1);
    }
    @Test void cancellingFreeRevisionReturnsItsFreeCountEvenWhenPaidOneExists() {
        long id = project(1);
        add(id, false);
        add(id, false);
        projects.cancel(id, 1);
        add(id, false);
        assertThat(projects.get(id).revisions()).extracting(r -> r.amount()).containsExactly(0L, 100L, 0L);
    }
}
