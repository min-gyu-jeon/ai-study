package kr.ledgerreader.ledger;

import java.util.List;
import kr.ledgerreader.common.ApiException;

public record Row(String date, String item, String income, String expense, String balance, String memo,
                  List<String> doubts, boolean checked) {
    public static final List<String> FIELDS = List.of("date", "item", "income", "expense", "balance", "memo");

    public Row {
        date = cell(date, 40);
        item = cell(item, 200);
        income = cell(income, 40);
        expense = cell(expense, 40);
        balance = cell(balance, 40);
        memo = cell(memo, 500);
        if (doubts != null && doubts.stream().anyMatch(field -> field == null || !FIELDS.contains(field))) {
            throw ApiException.invalid("확인할 칸 이름이 잘못되었습니다.");
        }
        doubts = doubts == null ? List.of() : doubts.stream().distinct().toList();
    }

    public static String cell(String value, int max) {
        if (value == null) {
            return "";
        }
        if (value.length() > max || value.indexOf(0) >= 0) {
            throw ApiException.invalid("칸의 글자가 너무 길거나 허용되지 않는 문자가 있습니다.");
        }
        return value;
    }
}
