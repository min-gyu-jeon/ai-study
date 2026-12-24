package kr.revisionapproval.project;
import kr.revisionapproval.approval.ApprovalService;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.transaction.support.TransactionTemplate;
@Configuration
public class DemoData {
    @Bean
    @ConditionalOnProperty(name = "app.demo-data", havingValue = "true")
    public ApplicationRunner demo(ProjectRepository repository,
            ProjectService service,
            ApprovalService approvals,
            TransactionTemplate transaction) {
        return args -> transaction.executeWithoutResult(status -> {
            if (repository.count() == 0) {
                long id = service.create("한낮필름", "봄 신제품 홍보 영상", "모아커피 (예시)", 2, 50000, false).id();
                service.add(id, "자막 오탈자 수정", false);
                service.add(id, "로고 위치를 오른쪽 아래로 이동", false);
                service.add(id, "색보정이 빠진 컷 바로잡기", true);
                service.add(id, "배경 음악을 밝은 곡으로 교체", false);
                approvals.decide(approvals.issue(id, 4).token(), "APPROVE", "이서연", "", 50000);
                service.add(id, "마지막 장면에 매장 전경 컷 추가", false);
            }
        });
    }
}
