package kr.ledgerreader.ledger;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import kr.ledgerreader.check.LedgerCheck;

public record LedgerView(long id, long version, String title, int year, String openingBalance, String status,
                         String error, Integer progress, Instant createdAt, LedgerCheck.Summary summary,
                         boolean restorable, List<RowView> rows, List<Row> draft) {
    static LedgerView from(Ledger ledger, LedgerCheck.Result check, List<Row> draft) {
        return new LedgerView(ledger.id(), ledger.version(), ledger.title(), ledger.year(), ledger.openingBalance(),
            ledger.status(), ledger.error(), ledger.progress(), ledger.createdAt(), check.summary(), ledger.restorable(),
            check.rows().stream().map(RowView::from).toList(), draft);
    }

    public record RowView(String date, String item, String income, String expense, String balance, String memo,
                          List<String> doubts, boolean checked, Map<String, String> alternatives,
                          List<LedgerCheck.Issue> issues, boolean verified, boolean unverified) {
        static RowView from(LedgerCheck.CheckedRow checked) {
            Row row = checked.source();
            return new RowView(row.date(), row.item(), row.income(), row.expense(), row.balance(), row.memo(),
                row.doubts(), row.checked(), row.alternatives(), checked.issues(), checked.verified(), checked.unverified());
        }
    }

    public record ListEntry(long id, String title, String status, Instant createdAt, LedgerCheck.Summary summary) {
        static ListEntry from(LedgerRepository.Listing listing, LedgerCheck.Summary summary) {
            return new ListEntry(listing.getId(), listing.getTitle(), listing.getStatus(), listing.getCreatedAt(),
                summary);
        }
    }
}
