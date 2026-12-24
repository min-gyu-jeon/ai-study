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
        error = null;
    }

    void begin() {
        attempt++;
        status = "READING";
        error = null;
        progress = null;
    }

    void complete(String rowsJson) {
        this.rowsJson = rowsJson;
        status = "READY";
        error = null;
        progress = null;
    }

    /** 이전에 읽은 줄이 있으면 그 표를 계속 쓸 수 있게 둔다. */
    void fail(String reason, boolean hasRows) {
        status = hasRows ? "READY" : "FAILED";
        error = reason;
        progress = null;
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

    Photo photo() {
        return new Photo(photo, photoType);
    }

    long attempt() {
        return attempt;
    }
}
