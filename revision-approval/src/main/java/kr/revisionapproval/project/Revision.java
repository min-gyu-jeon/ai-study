package kr.revisionapproval.project;
import jakarta.persistence.*;
import java.time.*;
import kr.revisionapproval.common.ApiException;
@Entity
@Table(name = "revisions")
public class Revision {
    public enum Status {
        FREE, PENDING, APPROVED, DECLINED, CANCELLED
    }
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY) private Long id;
    @ManyToOne(fetch = FetchType.LAZY) @JoinColumn(name = "project_id") private Project project;
    private int seq;
    private String description;
    private boolean excluded;
    private long amount;
    @Enumerated(EnumType.STRING) private Status status;
    private LocalDate requestedOn;
    private String tokenHash;
    private Instant linkCreatedAt;
    private Instant linkExpiresAt;
    private Instant viewedAt;
    private Instant decidedAt;
    private String decidedBy;
    private String note;
    protected Revision() {
    }
    Revision(Project project, int seq, String description, boolean excluded, long amount, Instant now) {
        this.project = project;
        this.seq = seq;
        this.description = description;
        this.excluded = excluded;
        this.amount = amount;
        status = amount == 0 ? Status.FREE : Status.PENDING;
        requestedOn = now.atZone(ZoneId.of("Asia/Seoul")).toLocalDate();
    }
    public boolean active() {
        return status != Status.CANCELLED && status != Status.DECLINED;
    }
    /** 무료 횟수를 쓰고 있는 요청인지. 취소하면 그 횟수는 다시 쓸 수 있다. */
    public boolean usesFreeCount() {
        return status == Status.FREE && !excluded;
    }
    public void cancel() {
        if (status != Status.FREE && status != Status.PENDING) {
            throw ApiException.conflict();
        }
        status = Status.CANCELLED;
        tokenHash = null;
    }
    public void issue(String hash, Instant now) {
        if (status != Status.PENDING) {
            throw ApiException.conflict();
        }
        tokenHash = hash;
        linkCreatedAt = now;
        linkExpiresAt = now.plus(Duration.ofDays(14));
        viewedAt = null;
    }
    public void checkLink(Instant now) {
        if (status == Status.CANCELLED) {
            throw ApiException.linkMissing();
        }
        if (!now.isBefore(linkExpiresAt)) {
            throw new ApiException(410, "LINK_EXPIRED", "승인 링크가 만료되었습니다.");
        }
    }
    public void decide(String decision, String name, String note, long amount, Instant now) {
        if (status != Status.PENDING) {
            throw new ApiException(409, "ALREADY_DECIDED", "이미 처리된 요청입니다.");
        }
        if (this.amount != amount) {
            throw ApiException.conflict();
        }
        status = switch (decision) {
            case "APPROVE" -> Status.APPROVED;
            case "DECLINE" -> Status.DECLINED;
            default -> throw ApiException.invalid();
        };
        decidedBy = name;
        this.note = note;
        decidedAt = now;
    }
    public Project project() {
        return project;
    }
    public int seq() {
        return seq;
    }
    public String description() {
        return description;
    }
    public boolean excluded() {
        return excluded;
    }
    public long amount() {
        return amount;
    }
    public Status status() {
        return status;
    }
    public LocalDate requestedOn() {
        return requestedOn;
    }
    public Instant linkCreatedAt() {
        return linkCreatedAt;
    }
    public Instant linkExpiresAt() {
        return linkExpiresAt;
    }
    public Instant viewedAt() {
        return viewedAt;
    }
    public Instant decidedAt() {
        return decidedAt;
    }
    public String decidedBy() {
        return decidedBy;
    }
    public String note() {
        return note;
    }
    public void markViewed(Instant now) {
        if (viewedAt == null) {
            viewedAt = now;
        }
    }
}
