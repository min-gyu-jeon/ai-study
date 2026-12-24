package kr.revisionapproval.project;
import java.time.*;
import java.util.*;
import kr.revisionapproval.project.*;
public record Detail(long id,
        String studio,
        String name,
        String client,
        int freeCount,
        long freeUsed,
        long fee,
        boolean vatIncluded,
        Instant createdAt,
        Totals totals,
        List<RevisionDto> revisions) {
    public static Detail from(Project p) {
        Summary s = Summary.from(p);
        return new Detail(s.id(),
                s.studio(),
                s.name(),
                s.client(),
                s.freeCount(),
                s.freeUsed(),
                s.fee(),
                s.vatIncluded(),
                s.createdAt(),
                s.totals(),
                p.revisions().stream().map(RevisionDto::from).toList());
    }
}
