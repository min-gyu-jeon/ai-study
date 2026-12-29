package kr.ledgerreader.check;

import java.util.List;
import kr.ledgerreader.ledger.Row;

/**
 * 금액을 한 칸에 +/−로 적은 장부의 부호를 수입 칸과 지출 칸으로 옮긴다.
 * 보통 장부의 환불이나 취소(지출 칸의 음수)를 바꾸지 않도록, +가 적혀 있거나 옮겨야 잔액이 맞을 때만 옮긴다.
 */
public final class SignedAmounts {
    private SignedAmounts() {
    }

    public static List<Row> split(String openingBalance, List<Row> rows) {
        var split = rows.stream().map(SignedAmounts::split).toList();
        boolean signed = rows.stream().anyMatch(row -> plus(row.income()) || plus(row.expense()));
        int gain = verified(openingBalance, split) - verified(openingBalance, rows);
        if (gain > 0) {
            return split;
        }
        if (gain < 0 || !signed) {
            return rows;
        }
        boolean mixed = rows.stream()
            .anyMatch(row -> !row.total() && (unsigned(row.income()) || unsigned(row.expense())));
        if (!mixed) {
            return split;
        }
        var kept = rows.stream().map(SignedAmounts::keepRefund).toList();
        return verified(openingBalance, kept) < verified(openingBalance, rows) ? rows : kept;
    }

    private static boolean unsigned(String value) {
        return !LedgerCheck.emptyAmount(value) && !plus(value) && !minus(value);
    }

    private static Row keepRefund(Row row) {
        var doubts = new java.util.ArrayList<>(row.doubts());
        if (minus(row.income())) {
            doubts.add("income");
        }
        if (minus(row.expense())) {
            doubts.add("expense");
        }
        if (doubts.size() == row.doubts().size()) {
            return split(row);
        }
        return new Row(row.date(), row.item(), row.income(), row.expense(), row.balance(), row.memo(),
            doubts, row.checked(), row.alternatives());
    }

    private static int verified(String openingBalance, List<Row> rows) {
        return LedgerCheck.run(2000, openingBalance, rows).summary().verified();
    }

    private static Row split(Row row) {
        boolean one = LedgerCheck.emptyAmount(row.income()) != LedgerCheck.emptyAmount(row.expense());
        String value = LedgerCheck.emptyAmount(row.income()) ? row.expense() : row.income();
        if (!one || !plus(value) && !minus(value)) {
            return row;
        }
        String amount = value.strip().substring(1).strip();
        String from = LedgerCheck.emptyAmount(row.income()) ? "expense" : "income";
        String to = plus(value) ? "income" : "expense";
        var doubts = row.doubts().stream().map(field -> field.equals(from) ? to : field).toList();
        return new Row(row.date(), row.item(), plus(value) ? amount : "", plus(value) ? "" : amount, row.balance(),
            row.memo(), doubts, row.checked(), row.alternatives());
    }

    private static boolean plus(String value) {
        return value.strip().matches("[+＋].*") && LedgerCheck.amount(value) != null;
    }

    private static boolean minus(String value) {
        return value.strip().matches("[−△▲-].*") && LedgerCheck.amount(value) != null;
    }
}
