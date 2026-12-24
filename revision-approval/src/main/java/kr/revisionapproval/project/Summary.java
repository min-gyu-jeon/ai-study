package kr.revisionapproval.project;
import java.time.*;
import java.util.*;
import kr.revisionapproval.project.*;
public record Summary(long id,
        String studio,
        String name,
        String client,
        int freeCount,
        long freeUsed,
        long fee,
        boolean vatIncluded,
        Instant createdAt,
        Totals totals) {
    public static Summary from(Project p) {
        long pending = p.revisions().stream().filter(r -> r.status() == Revision.Status.PENDING)
                .mapToLong(r -> r.amount()).sum();
        long approved = p.revisions().stream().filter(r -> r.status() == Revision.Status.APPROVED)
                .mapToLong(r -> r.amount()).sum();
        return new Summary(p.id(),
                p.studio(),
                p.name(),
                p.client(),
                p.freeCount(),
                p.freeUsed(),
                p.fee(),
                p.vatIncluded(),
                p.createdAt(),
                new Totals(pending, approved));
    }
}
