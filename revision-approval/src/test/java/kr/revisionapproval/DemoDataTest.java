package kr.revisionapproval;
import kr.revisionapproval.project.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.transaction.support.TransactionTemplate;
import static org.assertj.core.api.Assertions.assertThat;
class DemoDataTest extends ContractSupport {
    @Autowired ProjectRepository repository;
    @Autowired TransactionTemplate transaction;
    @Test
    void demoSeedsApprovedAndPendingVideoRevisionsOnlyOnce() throws Exception {
        transaction.executeWithoutResult(status -> {
            jdbc.update("delete from revisions");
            jdbc.update("delete from projects");
        });
        var runner = new DemoData().demo(repository, projects, approvals, transaction);
        runner.run(null);
        runner.run(null);
        assertThat(projects.list()).hasSize(1);
        var project = projects.get(projects.list().getFirst().id());
        assertThat(project.studio()).isEqualTo("한낮필름");
        assertThat(project.name()).isEqualTo("봄 신제품 홍보 영상");
        assertThat(project.client()).isEqualTo("모아커피 (예시)");
        assertThat(project.freeCount()).isEqualTo(2);
        assertThat(project.fee()).isEqualTo(50000);
        assertThat(project.vatIncluded()).isFalse();
        assertThat(project.revisions()).extracting(r -> r.status().name())
        .containsExactly("FREE", "FREE", "FREE", "APPROVED", "PENDING");
        assertThat(project.revisions().get(2).excluded()).isTrue();
        assertThat(project.revisions().get(3).decidedBy()).isEqualTo("이서연");
        assertThat(project.revisions().get(4).linkCreatedAt()).isNull();
        assertThat(project.totals().approved()).isEqualTo(50000);
        assertThat(project.totals().pending()).isEqualTo(50000);
    }
}
