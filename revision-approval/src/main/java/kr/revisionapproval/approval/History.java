package kr.revisionapproval.approval;
import java.time.*;
import java.util.*;
import kr.revisionapproval.project.*;
public record History(int seq,
        String description,
        boolean excluded,
        long amount,
        Revision.Status status,
        LocalDate requestedOn) {
    public static History from(Revision h) {
        return new History(h.seq(), h.description(), h.excluded(), h.amount(), h.status(), h.requestedOn());
    }
}
