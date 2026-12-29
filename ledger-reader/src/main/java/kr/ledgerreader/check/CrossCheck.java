package kr.ledgerreader.check;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;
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
            .filter(field -> !row.get(field).isBlank() && same(field, row.get(field), other.get(field)))
            .mapToInt(field -> field.equals("date") || field.equals("memo") ? 1 : 3).sum();
    }

    private static int substantial(Row row) {
        boolean multiple = Row.FIELDS.stream().filter(field -> !row.get(field).isBlank()).count() >= 2;
        return multiple || Row.MONEY.stream().anyMatch(field -> LedgerCheck.amount(row.get(field)) != null) ? 1 : 0;
    }

    /** 다른 모델은 글자는 읽어도 칸을 잘못 나누곤 한다. 옆 칸에 붙거나 밀린 글자는 다르게 읽은 것으로 치지 않는다. */
    private static Row annotate(Row row, Row other) {
        var alternatives = new LinkedHashMap<String, String>();
        for (String field : Row.FIELDS) {
            if (same(field, row.get(field), other.get(field)) || seenElsewhere(field, row, other)) {
                continue;
            }
            String reading = withoutNeighbours(field, row, other);
            if (!same(field, row.get(field), reading)) {
                alternatives.put(field, reading);
            }
        }
        return row.withAlternatives(alternatives);
    }

    /**
     * 같은 글자를 다른 칸에 넣었는지 본다. 수입과 지출을 바꿔 넣은 것은 진짜 차이이므로 금액 칸끼리는 보지 않는다.
     * 두 모델이 똑같이 읽은 칸의 글자는 밀려온 것이 아니므로 근거로 쓰지 않는다.
     * 같은 칸에서는 금액 뒤에 글자가 붙은 경우만 본다. ‘항목’과 ‘다른 항목’은 다르게 읽은 것이다.
     */
    private static boolean seenElsewhere(String field, Row row, Row other) {
        // 그 칸에서 다른 금액을 읽었다면 밀린 것이 아니라 다르게 읽은 것이다.
        boolean otherAmount = Row.MONEY.contains(field) && LedgerCheck.amount(other.get(field)) != null;
        return !row.get(field).isBlank() && !otherAmount && Row.FIELDS.stream()
            .filter(place -> place.equals(field) ? Row.MONEY.contains(field)
                : !(Row.MONEY.contains(field) && Row.MONEY.contains(place))
                    && !same(place, row.get(place), other.get(place)))
            .anyMatch(place -> !cut(field, row.get(field), other.get(place)).equals(compact(other.get(place))));
    }

    private static String withoutNeighbours(String field, Row row, Row other) {
        String rest = other.get(field);
        for (String neighbour : Row.FIELDS) {
            if (!neighbour.equals(field) && !row.get(neighbour).isBlank()
                && !same(neighbour, row.get(neighbour), other.get(neighbour))
                && !(Row.MONEY.contains(field) && Row.MONEY.contains(neighbour))) {
                String cut = cut(neighbour, row.get(neighbour), rest);
                rest = cut.equals(compact(rest)) ? rest : cut;
            }
        }
        return rest;
    }

    /** text에서 value를 뺀 나머지. 숫자는 더 긴 숫자의 일부이거나(1,300 속의 300) 부호가 다르면 빼지 않는다. */
    private static String cut(String field, String value, String text) {
        String rest = compact(text);
        var forms = field.equals("date") ? List.of(compact(value), slashAsOne(value)) : List.of(compact(value));
        for (String form : forms) {
            if (form.length() >= 2) {
                rest = rest.replaceFirst("(?<![0-9,+−–△▲(-])" + Pattern.quote(form) + "(?![0-9,]|\\.[0-9])", "");
            }
        }
        return rest;
    }

    private static boolean same(String field, String value, String other) {
        if (key(field, value).equals(key(field, other))) {
            return true;
        }
        String digits = compact(other);
        return field.equals("date") && digits.matches("[0-9]+") && (digits.equals(slashAsOne(value))
            || digits.length() == 4 && digits.equals(value.replaceAll("[^0-9]", "")));
    }

    /** 다른 모델은 날짜의 빗금을 1로 읽곤 한다(02/03이 02103). */
    private static String slashAsOne(String date) {
        return compact(date).replaceAll("[^0-9]", "1");
    }

    private static String compact(String text) {
        return text.replaceAll("(?U)\\s", "");
    }

    /** 뜻이 같은 표기는 같게 본다. 띄어쓰기와 문장 부호, 숫자 0과 영문 O의 차이는 무시한다. */
    private static String key(String field, String value) {
        if (field.equals("date")) {
            return value.replaceAll("[^0-9〃]+", " ").strip();
        }
        Long amount = Row.MONEY.contains(field) ? LedgerCheck.amount(value) : null;
        return amount != null ? amount.toString()
            : value.replaceAll("[^\\p{L}\\p{N}〃]", "").toLowerCase(Locale.ROOT).replace('o', '0');
    }
}
