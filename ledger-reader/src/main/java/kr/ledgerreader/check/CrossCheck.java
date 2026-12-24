package kr.ledgerreader.check;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import kr.ledgerreader.ledger.Row;

/** 두 모델이 읽은 줄을 맞춰 보고, 다르게 읽은 칸에 다른 쪽의 글자를 남긴다. 값은 고치지 않는다. */
public final class CrossCheck {
    /** missed는 다른 모델만 찾은 줄의 수다. */
    public record Result(List<Row> rows, int missed) {
    }

    private CrossCheck() {
    }

    public static Result compare(List<Row> rows, List<Row> others) {
        int[][] best = new int[rows.size() + 1][others.size() + 1];
        for (int i = rows.size() - 1; i >= 0; i--) {
            for (int j = others.size() - 1; j >= 0; j--) {
                best[i][j] = Math.max(Math.max(best[i + 1][j], best[i][j + 1]),
                    alike(rows.get(i), others.get(j)) + best[i + 1][j + 1]);
            }
        }
        var result = new ArrayList<>(rows);
        int missed = 0;
        int i = 0;
        int j = 0;
        while (i < rows.size() && j < others.size()) {
            int alike = alike(rows.get(i), others.get(j));
            if (alike > 0 && best[i][j] == alike + best[i + 1][j + 1]) {
                result.set(i, annotate(rows.get(i), others.get(j)));
                i++;
                j++;
            } else if (best[i][j] == best[i + 1][j]) {
                i++;
            } else {
                missed += substantial(others.get(j++));
            }
        }
        while (j < others.size()) {
            missed += substantial(others.get(j++));
        }
        return new Result(List.copyOf(result), missed);
    }

    /** 날짜와 메모는 여러 줄에 똑같이 나오므로, 같은 줄이라는 근거로는 약하게 본다. */
    private static int alike(Row row, Row other) {
        return Row.FIELDS.stream()
            .filter(field -> !row.get(field).isBlank() && key(field, row).equals(key(field, other)))
            .mapToInt(field -> field.equals("date") || field.equals("memo") ? 1 : 3).sum();
    }

    private static int substantial(Row row) {
        return Row.FIELDS.stream().filter(field -> !row.get(field).isBlank()).count() >= 2 ? 1 : 0;
    }

    private static Row annotate(Row row, Row other) {
        var alternatives = new LinkedHashMap<String, String>();
        for (String field : Row.FIELDS) {
            if (!key(field, row).equals(key(field, other))) {
                alternatives.put(field, other.get(field));
            }
        }
        return row.withAlternatives(alternatives);
    }

    /** 뜻이 같은 표기는 같게 본다. 띄어쓰기와 문장 부호, 숫자 0과 영문 O의 차이는 무시한다. */
    private static String key(String field, Row row) {
        String value = row.get(field);
        if (field.equals("date")) {
            return value.replaceAll("[^0-9〃]+", " ").strip();
        }
        Long amount = Row.MONEY.contains(field) ? LedgerCheck.amount(value) : null;
        return amount != null ? amount.toString()
            : value.replaceAll("[^\\p{L}\\p{N}〃]", "").toLowerCase(Locale.ROOT).replace('o', '0');
    }
}
