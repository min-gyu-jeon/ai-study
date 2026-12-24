package kr.revisionapproval.approval;
import kr.revisionapproval.common.ApiException;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.*;
import java.security.Principal;
@RestController @RequestMapping("/api/public/approval")
public class ApprovalController {
    private final ApprovalService approvals;
    public ApprovalController(ApprovalService approvals) {
        this.approvals = approvals;
    }
    public record Decision(String decision, String name, String note, Long amount) {
    }
    @GetMapping ResponseEntity<Approval> view(@RequestHeader(value = "X-Approval-Token",
            required = false) String token,
            Principal principal) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(approvals.view(token, principal != null));
    }
    @PostMapping("/decision") ResponseEntity<Approval> decide(@RequestHeader(value = "X-Approval-Token",
            required = false) String token,
            @RequestBody Decision body) {
        if (body.amount == null) {
            throw ApiException.invalid();
        }
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(approvals.decide(token,
                body.decision,
                body.name,
                body.note,
                body.amount));
    }
}
