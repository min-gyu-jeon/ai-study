package kr.ledgerreader.ledger;

import jakarta.persistence.LockModeType;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

interface LedgerRepository extends JpaRepository<Ledger, Long> {
    interface Listing {
        Long getId();

        String getTitle();

        String getStatus();

        Instant getCreatedAt();

        int getYear();

        String getOpeningBalance();

        String getRowsJson();
    }

    @Query("""
        select l.id as id, l.title as title, l.status as status, l.createdAt as createdAt,
               l.year as year, l.openingBalance as openingBalance, l.rowsJson as rowsJson
        from Ledger l order by l.createdAt desc, l.id desc
        """)
    List<Listing> listings();

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select l from Ledger l where l.id = :id")
    Optional<Ledger> lock(long id);

    @Query("select l.id from Ledger l where l.status = 'READING'")
    List<Long> pending();

    @Query("select l.photo from Ledger l where l.id = :id and l.status = 'READING' and l.attempt = :attempt")
    Optional<byte[]> readPhoto(long id, long attempt);
}
