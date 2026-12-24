package kr.revisionapproval.project;
import jakarta.persistence.*;
import java.time.Instant;
import java.util.*;
@Entity
@Table(name = "projects")
public class Project {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY) private Long id;
    private String studio;
    private String name;
    private String client;
    private int freeCount;
    private long fee;
    private boolean vatIncluded;
    private Instant createdAt;
    @OneToMany(mappedBy = "project") @OrderBy("seq ASC")
    private List<Revision> revisions = new ArrayList<>();
    protected Project() {
    }
    Project(String studio, String name, String client, int freeCount, long fee, boolean vatIncluded, Instant now) {
        this.studio = studio;
        this.name = name;
        this.client = client;
        this.freeCount = freeCount;
        this.fee = fee;
        this.vatIncluded = vatIncluded;
        this.createdAt = now;
    }
    public Revision register(String description, boolean excluded, Instant now) {
        int seq = revisions.isEmpty() ? 1 : revisions.getLast().seq() + 1;
        long amount = excluded || freeUsed() < freeCount ? 0 : fee;
        Revision revision = new Revision(this, seq, description, excluded, amount, now);
        revisions.add(revision);
        return revision;
    }
    public long freeUsed() {
        return revisions.stream().filter(Revision::usesFreeCount).count();
    }
    public Long id() {
        return id;
    }
    public String studio() {
        return studio;
    }
    public String name() {
        return name;
    }
    public String client() {
        return client;
    }
    public int freeCount() {
        return freeCount;
    }
    public long fee() {
        return fee;
    }
    public boolean vatIncluded() {
        return vatIncluded;
    }
    public Instant createdAt() {
        return createdAt;
    }
    public List<Revision> revisions() {
        return List.copyOf(revisions);
    }
}
