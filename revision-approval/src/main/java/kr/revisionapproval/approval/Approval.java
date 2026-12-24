package kr.revisionapproval.approval;
import java.time.*;
import java.util.*;
import kr.revisionapproval.project.*;
public record Approval(String studio,
        String project,
        String client,
        int freeCount,
        boolean vatIncluded,
        int seq,
        String description,
        long amount,
        Revision.Status status,
        LocalDate requestedOn,
        Instant expiresAt,
        Instant decidedAt,
        String decidedBy,
        String note,
        List<History> history) {
    public static Approval from(Revision r) {
        Project p = r.project();
        return new Approval(p.studio(),
                p.name(),
                p.client(),
                p.freeCount(),
                p.vatIncluded(),
                r.seq(),
                r.description(),
                r.amount(),
                r.status(),
                r.requestedOn(),
                r.linkExpiresAt(),
                r.decidedAt(),
                r.decidedBy(),
                r.note(),
                p.revisions().stream().filter(h -> h.seq()<r.seq() && h.active()).map(History::from).toList());
    }
}
