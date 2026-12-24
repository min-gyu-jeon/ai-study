package kr.ledgerreader.ledger;

import java.util.List;
import kr.ledgerreader.check.LedgerCheck;
import kr.ledgerreader.common.ApiException;

public record LedgerInput(String title, int year, String openingBalance, List<Row> rows) {
    public LedgerInput {
        title = Row.cell(title, 80);
        openingBalance = Row.cell(openingBalance, 40);
        if (title.isBlank() || year < 2000 || year > 2100) {
            throw ApiException.invalid("제목과 장부 연도를 확인해 주세요.");
        }
        if (!LedgerCheck.emptyAmount(openingBalance) && LedgerCheck.amount(openingBalance) == null) {
            throw ApiException.invalid("기초 잔액을 해석할 수 없습니다.");
        }
        if (rows == null || rows.size() > 300 || rows.stream().anyMatch(row -> row == null)) {
            throw ApiException.invalid("장부 줄은 최대 300개까지 저장할 수 있습니다.");
        }
        rows = List.copyOf(rows);
    }
}
