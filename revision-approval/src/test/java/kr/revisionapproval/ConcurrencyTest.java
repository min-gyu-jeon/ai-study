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
class ConcurrencyTest extends ContractSupport {
    @Test void concurrentDecisions() throws Exception {
        long id = project(0);
        add(id, false);
        String token = link(id, 1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var barrier = new CyclicBarrier(2);
            Callable<Boolean> approve = () -> {
                barrier.await();
                try {
                    approvals.decide(token, "APPROVE", "a", "", 100);
                    return true;
                }catch (ApiException e) {
                    assertThat(e.status()).isEqualTo(409);
                    return false;
                }
            };
            Callable<Boolean> decline = () -> {
                barrier.await();
                try {
                    approvals.decide(token, "DECLINE", "b", "", 100);
                    return true;
                }catch (ApiException e) {
                    assertThat(e.status()).isEqualTo(409);
                    return false;
                }
            };
            var a = pool.submit(approve);
            var b = pool.submit(decline);
            assertThat(a.get(10, TimeUnit.SECONDS)).isNotEqualTo(b.get(10, TimeUnit.SECONDS));
        }
    }
    @Test void concurrentRegistration() throws Exception {
        long id = project(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var barrier = new CyclicBarrier(2);
            Callable<Void> task = () -> {
                barrier.await();
                add(id, false);
                return null;
            };
            var a = pool.submit(task);
            var b = pool.submit(task);
            a.get(10, TimeUnit.SECONDS);
            b.get(10, TimeUnit.SECONDS);
        }
        assertThat(projects.get(id).revisions()).extracting(r -> r.seq()).containsExactly(1, 2);
        assertThat(projects.get(id).revisions()).extracting(r -> r.amount()).containsExactly(0L, 100L);
    }
}
