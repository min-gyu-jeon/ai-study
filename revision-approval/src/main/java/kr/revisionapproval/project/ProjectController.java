package kr.revisionapproval.project;
import kr.revisionapproval.approval.ApprovalService;
import kr.revisionapproval.approval.Link;
import kr.revisionapproval.common.ApiException;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.*;
import java.util.List;
@RestController @RequestMapping("/api/projects")
public class ProjectController {
    private final ProjectService projects;
    private final ApprovalService approvals;
    public ProjectController(ProjectService projects, ApprovalService approvals) {
        this.projects = projects;
        this.approvals = approvals;
    }
    public record Create(String studio, String name, String client, Integer freeCount, Long fee, Boolean vatIncluded) {
    }
    public record Add(String description, Boolean excluded) {
    }
    @GetMapping List<Summary> list() {
        return projects.list();
    }
    @PostMapping @ResponseStatus(HttpStatus.CREATED)
    Detail create(@RequestBody Create body) {
        if (body.freeCount == null || body.fee == null || body.vatIncluded == null) {
            throw ApiException.invalid();
        }
        return projects.create(body.studio, body.name, body.client, body.freeCount, body.fee, body.vatIncluded);
    }
    @GetMapping("/{id}") Detail get(@PathVariable long id) {
        return projects.get(id);
    }
    @PostMapping("/{id}/revisions") @ResponseStatus(HttpStatus.CREATED)
    Detail add(@PathVariable long id, @RequestBody Add body) {
        if (body.excluded == null) {
            throw ApiException.invalid();
        }
        return projects.add(id, body.description, body.excluded);
    }
    @PostMapping("/{id}/revisions/{seq}/link")
    ResponseEntity<Link> issue(@PathVariable long id, @PathVariable int seq) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(approvals.issue(id, seq));
    }
    @PostMapping("/{id}/revisions/{seq}/cancel")
    Detail cancel(@PathVariable long id, @PathVariable int seq) {
        return projects.cancel(id, seq);
    }
}
