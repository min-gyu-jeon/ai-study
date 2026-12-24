package kr.ledgerreader.check;

import java.util.ArrayList;
import java.util.List;
import kr.ledgerreader.ledger.Row;

/**
 * 제목 줄이 없는 장부에서 모델이 수입과 지출 칸을 뒤바꿔 넣은 줄을 바로잡는다. 금액은 바꾸지 않는다.
 * 한두 줄이면 쓴 사람의 실수일 수 있어 그대로 두고, 여러 줄이 옮겼을 때 잔액과 정확히 맞으면 칸을 잘못 나눈 것으로 본다.
 */
public final class BalanceColumns {
    private static final int ENOUGH = 3;

    public record Result(List<Row> rows, int moved) {
    }

    private BalanceColumns() {
    }

    public static Result place(String openingBalance, List<Row> rows) {
        var result = new ArrayList<Row>();
        int moved = 0;
        Long previous = LedgerCheck.amount(openingBalance);
        for (Row row : rows) {
            Long balance = LedgerCheck.amount(row.balance());
            boolean swapped = previous != null && balance != null && misplaced(row, balance - previous);
            result.add(swapped ? row.swapAmounts() : row);
            moved += swapped ? 1 : 0;
            previous = balance;
        }
        return moved >= ENOUGH ? new Result(List.copyOf(result), moved) : new Result(rows, 0);
    }

    private static boolean misplaced(Row row, long change) {
        Long income = LedgerCheck.amount(row.income());
        Long expense = LedgerCheck.amount(row.expense());
        return change != 0 && (income != null && LedgerCheck.emptyAmount(row.expense()) && change == -income
            || expense != null && LedgerCheck.emptyAmount(row.income()) && change == expense);
    }
}
