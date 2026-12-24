package kr.revisionapproval.project;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import kr.revisionapproval.common.ApiException;
@Service @Transactional
public class ProjectService {
    private final ProjectRepository projects;
    private final RevisionRepository revisions;
    private final Clock clock;
    public ProjectService(ProjectRepository projects, RevisionRepository revisions, Clock clock) {
        this.projects = projects;
        this.revisions = revisions;
        this.clock = clock;
    }
    public Detail create(String studio, String name, String client, int freeCount, long fee, boolean vatIncluded) {
        if (freeCount < 0 || freeCount > 100 || fee < 1 || fee > 100_000_000) {
            throw ApiException.invalid();
        }
        Project project = new Project(
                ApiException.trim(studio, 1, 80),
                ApiException.trim(name, 1, 80),
                ApiException.trim(client, 1, 80),
                freeCount, fee, vatIncluded, clock.instant());
        return Detail.from(projects.save(project));
    }
    public Detail get(long id) {
        return Detail.from(projects.findById(id).orElseThrow(ApiException::missing));
    }
    public List<Summary> list() {
        return projects.findAllByOrderByCreatedAtDescIdDesc().stream().map(Summary::from).toList();
    }
    public Detail add(long id, String description, boolean excluded) {
        Project p = projects.lock(id).orElseThrow(ApiException::missing);
        revisions.save(p.register(ApiException.trim(description, 1, 1000), excluded, clock.instant()));
        return Detail.from(p);
    }
    public Detail cancel(long id, int seq) {
        Project p = projects.lock(id).orElseThrow(ApiException::missing);
        revisions.lock(id, seq).orElseThrow(ApiException::missing).cancel();
        return Detail.from(p);
    }
}
