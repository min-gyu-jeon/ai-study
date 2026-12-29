package kr.ledgerreader.ledger;

import java.util.List;
import java.util.Map;
import kr.ledgerreader.common.ApiException;

public record Row(String date, String item, String income, String expense, String balance, String memo,
                  List<String> doubts, boolean checked, Map<String, String> alternatives) {
    public static final List<String> FIELDS = List.of("date", "item", "income", "expense", "balance", "memo");
    public static final List<String> MONEY = List.of("income", "expense", "balance");

    public Row {
        date = cell(date, limit("date"));
        item = cell(item, limit("item"));
        income = cell(income, limit("income"));
        expense = cell(expense, limit("expense"));
        balance = cell(balance, limit("balance"));
        memo = cell(memo, limit("memo"));
        if (doubts != null && doubts.stream().anyMatch(field -> field == null || !FIELDS.contains(field))) {
            throw ApiException.invalid("확인할 칸 이름이 잘못되었습니다.");
        }
        doubts = doubts == null ? List.of() : doubts.stream().distinct().toList();
        if (alternatives != null && !FIELDS.containsAll(alternatives.keySet())) {
            throw ApiException.invalid("확인할 칸 이름이 잘못되었습니다.");
        }
        alternatives = alternatives == null ? Map.of() : Map.copyOf(alternatives);
        alternatives.forEach((field, value) -> cell(value, limit(field)));
    }

    public Row(String date, String item, String income, String expense, String balance, String memo,
               List<String> doubts, boolean checked) {
        this(date, item, income, expense, balance, memo, doubts, checked, Map.of());
    }

    public boolean total() {
        return totalLabel(date) || totalLabel(item);
    }

    private static boolean totalLabel(String value) {
        return value.replaceAll("(?U)\\s", "").matches("합계|총계|소계|누계|계");
    }

    public Row withAlternatives(Map<String, String> readings) {
        return new Row(date, item, income, expense, balance, memo, doubts, checked, readings);
    }

    /** 수입과 지출 칸을 맞바꾼다. 확인할 칸 표시도 금액을 따라간다. */
    public Row swapAmounts() {
        var moved = doubts.stream().map(field -> field.equals("income") ? "expense"
            : field.equals("expense") ? "income" : field).toList();
        return new Row(date, item, expense, income, balance, memo, moved, checked, alternatives);
    }

    public String get(String field) {
        return switch (field) {
            case "date" -> date;
            case "item" -> item;
            case "income" -> income;
            case "expense" -> expense;
            case "balance" -> balance;
            case "memo" -> memo;
            default -> throw new IllegalArgumentException(field);
        };
    }

    public static int limit(String field) {
        return switch (field) {
            case "item" -> 200;
            case "memo" -> 500;
            default -> 40;
        };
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
