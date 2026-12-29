package kr.ledgerreader.ledger;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Lob;
import jakarta.persistence.Version;
import java.time.Instant;
import org.hibernate.annotations.DynamicUpdate;

@Entity
@DynamicUpdate
public class Ledger {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Version
    private long version;
    private String title;
    @Column(name = "ledger_year")
    private int year;
    private String openingBalance;
    private String status;
    private String error;
    private Integer progress;
    private Instant createdAt;
    @Column(columnDefinition = "TEXT")
    private String rowsJson;
    @Column(columnDefinition = "TEXT")
    private String draftJson;
    @Column(columnDefinition = "TEXT")
    private String previousJson;
    @Lob
    private byte[] photo;
    private String photoType;
    private long attempt;

    protected Ledger() {
    }

    Ledger(LedgerInput input, String rowsJson, Photo image, Instant createdAt, boolean reading) {
        replace(input, rowsJson);
        this.photo = image.bytes();
        this.photoType = image.type();
        this.createdAt = createdAt;
        this.status = reading ? "READING" : "READY";
    }

    void replace(LedgerInput input, String rowsJson) {
        title = input.title();
        year = input.year();
        openingBalance = input.openingBalance();
        this.rowsJson = rowsJson;
    }

    boolean restorable() {
        return previousJson != null;
    }

    void restore() {
        String current = rowsJson;
        rowsJson = previousJson;
        previousJson = current;
        clearNotice();
    }

    void clearNotice() {
        error = null;
    }

    void begin() {
        attempt++;
        status = "READING";
        error = null;
        progress = null;
        draftJson = null;
    }

    void draft(String rowsJson) {
        draftJson = rowsJson;
    }

    void complete(String rowsJson, String notice, boolean hasRows) {
        previousJson = hasRows ? this.rowsJson : null;
        this.rowsJson = rowsJson;
        status = "READY";
        error = notice;
        progress = null;
        draftJson = null;
    }

    /** 이전에 읽은 줄이 있으면 그 표를, 없으면 빠른 읽기 초안을 쓸 수 있게 둔다. */
    void fail(String reason, boolean hasRows) {
        if (!hasRows && draftJson != null) {
            complete(draftJson, reason + " 빠르게 읽은 초안을 열었으니 모든 칸을 확인해 주세요.", false);
            return;
        }
        status = hasRows ? "READY" : "FAILED";
        error = reason;
        progress = null;
        draftJson = null;
    }

    boolean reading(long number) {
        return "READING".equals(status) && attempt == number;
    }

    void progress(int count) {
        progress = count;
    }

    Long id() {
        return id;
    }

    long version() {
        return version;
    }

    String title() {
        return title;
    }

    int year() {
        return year;
    }

    String openingBalance() {
        return openingBalance;
    }

    String status() {
        return status;
    }

    String error() {
        return error;
    }

    Integer progress() {
        return progress;
    }

    Instant createdAt() {
        return createdAt;
    }

    String rowsJson() {
        return rowsJson;
    }

    String draftJson() {
        return draftJson;
    }

    Photo photo() {
        return new Photo(photo, photoType);
    }

    long attempt() {
        return attempt;
    }
}
