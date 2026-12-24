package kr.revisionapproval.project;
import java.time.*;
import java.util.*;
import kr.revisionapproval.project.*;
public record RevisionDto(int seq,
        String description,
        boolean excluded,
        long amount,
        Revision.Status status,
        LocalDate requestedOn,
        Instant linkCreatedAt,
        Instant linkExpiresAt,
        Instant viewedAt,
        Instant decidedAt,
        String decidedBy,
        String note) {
    public static RevisionDto from(Revision r) {
        return new RevisionDto(r.seq(),
                r.description(),
                r.excluded(),
                r.amount(),
                r.status(),
                r.requestedOn(),
                r.linkCreatedAt(),
                r.linkExpiresAt(),
                r.viewedAt(),
                r.decidedAt(),
                r.decidedBy(),
                r.note());
    }
}
