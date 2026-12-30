package kr.ledgerreader.check;

import static java.util.Locale.ROOT;

import java.time.DateTimeException;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import kr.ledgerreader.ledger.Row;

public final class LedgerCheck {
    private static final Pattern DATE = Pattern.compile(
        "(?:(\\d{4})([-./]))?(\\d{1,2})([-./])(\\d{1,2})");
    private static final Pattern KOREAN_DATE = Pattern.compile("(?:(\\d{4})년\\s*)?(\\d{1,2})월\\s*(\\d{1,2})일");

    public record Issue(String code, String field, String message, String suggestion) {
    }

    public record CheckedRow(Row source, LocalDate date, Long income, Long expense, Long balance,
                             List<Issue> issues, boolean verified) {
        public boolean unverified() {
            return !verified && !source.checked() && issues.isEmpty()
                && (income != null || expense != null || balance != null);
        }
    }

    public record Summary(int rows, int verified, int needsReview, int blocked, int unverified, long income,
                          long expense, Long lastBalance) {
    }

    public record Result(List<CheckedRow> rows, Summary summary) {
    }

    private record Calculation(Long previous, Long expected, Long balance, Long income, Long expense) {
        boolean verified() {
            return expected != null && expected.equals(balance);
        }

        boolean mismatch() {
            return expected != null && balance != null && !expected.equals(balance);
        }
    }

    private LedgerCheck() {
    }

    public static boolean emptyAmount(String value) {
        return value.isBlank() || value.strip().equals("-");
    }

    public static Long amount(String value) {
        String number = value.replaceAll("(?U)\\s", "");
        boolean negative = number.matches("^[−△▲-].*") || number.startsWith("(") && number.endsWith(")");
        if (number.startsWith("(") && number.endsWith(")")) {
            number = number.substring(1, number.length() - 1);
        } else if (negative || number.matches("^[+＋].*")) {
            number = number.substring(1);
        }
        number = number.replaceFirst("^₩", "").replaceFirst("원$", "");
        if (!number.matches("(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)")) {
            return null;
        }
        try {
            long parsed = Long.parseLong(number.replace(",", ""));
            return parsed >= 1_000_000_000_000L ? null : negative ? -parsed : parsed;
        } catch (NumberFormatException ex) {
            return null;
        }
    }

    private static boolean repeatDate(String value) {
        return List.of("", "〃", "\"", "''").contains(value.strip());
    }

    public static LocalDate date(String value, int year, LocalDate previous) {
        if (repeatDate(value)) {
            return previous;
        }
        var korean = KOREAN_DATE.matcher(value.strip());
        var numeric = DATE.matcher(value.strip());
        try {
            if (korean.matches()) {
                int y = korean.group(1) == null ? year : Integer.parseInt(korean.group(1));
                return LocalDate.of(y, Integer.parseInt(korean.group(2)), Integer.parseInt(korean.group(3)));
            }
            if (numeric.matches() && (numeric.group(1) == null || numeric.group(2).equals(numeric.group(4)))) {
                int y = numeric.group(1) == null ? year : Integer.parseInt(numeric.group(1));
                return LocalDate.of(y, Integer.parseInt(numeric.group(3)), Integer.parseInt(numeric.group(5)));
            }
        } catch (DateTimeException ex) {
            return null;
        }
        return null;
    }

    public static Result run(int year, String openingBalance, List<Row> rows) {
        var calculations = new ArrayList<Calculation>();
        Long previous = amount(openingBalance);
        Long lastBalance = previous;
        for (Row row : rows) {
            if (!row.checked() && row.total()) {
                continue;
            }
            Long income = amount(row.income());
            Long expense = amount(row.expense());
            Long balance = amount(row.balance());
            Long expected = null;
            if (previous != null && valid(row.income(), income) && valid(row.expense(), expense)) {
                expected = previous + zero(income) - zero(expense);
            }
            calculations.add(new Calculation(previous, expected, balance, income, expense));
            previous = emptyAmount(row.balance()) ? expected : balance;
            if (previous != null) {
                lastBalance = previous;
            }
        }
        var result = new ArrayList<CheckedRow>();
        LocalDate previousDate = null;
        LocalDate lastDate = null;
        int firstMonth = 0;
        int currentYear = year;
        boolean rolledOver = false;
        boolean firstContent = true;
        boolean explained = false;
        int i = 0;
        for (Row row : rows) {
            if (!row.checked() && row.total()) {
                var issue = new Issue("TOTAL_ROW", "item", "합계 줄을 지우거나 거래가 맞으면 확인해 주세요.", null);
                result.add(new CheckedRow(row, null, null, null, null, List.of(issue), false));
                continue;
            }
            var current = calculations.get(i);
            var next = i + 1 < calculations.size() ? calculations.get(i + 1) : null;
            var issues = new ArrayList<Issue>();
            boolean yearChanged = !rolledOver && crossesYear(row.date(), currentYear, firstMonth, lastDate);
            if (yearChanged) {
                currentYear++;
                rolledOver = true;
            }
            LocalDate date = date(row.date(), currentYear, previousDate);
            if (date == null && (!repeatDate(row.date()) || !row.date().isBlank())) {
                issues.add(new Issue("INVALID_DATE", "date", "날짜를 해석할 수 없습니다.", null));
            }
            if (firstContent && Row.FIELDS.stream().anyMatch(field -> !row.get(field).isBlank())) {
                firstContent = false;
                if (row.date().isBlank() && date == null) {
                    issues.add(new Issue("MISSING_DATE", "date", "첫 줄의 날짜를 입력해 주세요.", null));
                }
            }
            if (date != null) {
                if (row.date().strip().matches("\\d{4}.*")) {
                    rolledOver = false;
                    if (Math.abs(date.getYear() - year) <= 1) {
                        currentYear = date.getYear();
                    }
                }
                if (lastDate == null) {
                    firstMonth = date.getMonthValue();
                } else if (yearChanged) {
                    if (currentYear != year) {
                        issues.add(new Issue("YEAR_CHANGED", "date",
                            "해가 바뀐 것으로 보고 %d년으로 읽었습니다. 연도를 확인해 주세요.".formatted(currentYear), null));
                    }
                } else if (date.isBefore(lastDate)) {
                    issues.add(new Issue("DATE_ORDER", "date", "앞줄의 날짜보다 이릅니다.", null));
                }
                lastDate = date;
            }
            previousDate = date;
            invalidAmount(issues, "income", row.income(), current.income());
            invalidAmount(issues, "expense", row.expense(), current.expense());
            invalidAmount(issues, "balance", row.balance(), current.balance());
            if (zero(current.income()) != 0 && zero(current.expense()) != 0) {
                issues.add(new Issue("BOTH_AMOUNTS", "income", "수입과 지출이 모두 적혀 있습니다.", null));
            }
            boolean verified = current.verified();
            boolean explainsNext = false;
            if (current.mismatch() && !explained) {
                explainsNext = next != null && next.mismatch()
                    && current.expected() + zero(next.income()) - zero(next.expense()) == next.balance();
                boolean surrounded = (i == 0 || calculations.get(i - 1).verified()) && next != null && next.verified();
                issues.add(mismatch(row, current, explainsNext, surrounded));
            }
            explained = explainsNext && !row.checked();
            // 두 모델의 금액이 한 칸만 다르면 검산으로 가려진다. 여러 칸이 다르면 양쪽 모두 계산이 맞을 수 있다.
            var differences = Row.MONEY.stream().filter(row.alternatives()::containsKey)
                .map(row.alternatives()::get).toList();
            boolean settled = verified && (differences.size() < 2 || differences.stream().allMatch(String::isBlank));
            for (String field : Row.FIELDS) {
                String other = row.alternatives().get(field);
                if (other == null && !row.doubts().contains(field) || settled && Row.MONEY.contains(field)
                    || issues.stream().anyMatch(issue -> issue.field().equals(field))) {
                    continue;
                }
                issues.add(other == null
                    ? new Issue("DOUBT", field, "사진을 보고 이 칸을 확인해 주세요.", null)
                    : differ(field, other));
            }
            if (row.checked()) {
                issues.removeIf(issue -> !issue.code().startsWith("INVALID_"));
            }
            result.add(new CheckedRow(row, date, current.income(), current.expense(), current.balance(),
                List.copyOf(issues), verified));
            i++;
        }
        var summary = new Summary(rows.size(), (int) result.stream().filter(CheckedRow::verified).count(),
            (int) result.stream().filter(row -> !row.issues().isEmpty()).count(),
            (int) result.stream().filter(row -> row.issues().stream()
                .anyMatch(issue -> issue.code().startsWith("INVALID_") || issue.code().equals("TOTAL_ROW"))).count(),
            (int) result.stream().filter(CheckedRow::unverified).count(),
            result.stream().mapToLong(row -> zero(row.income())).sum(),
            result.stream().mapToLong(row -> zero(row.expense())).sum(), lastBalance);
        return new Result(List.copyOf(result), summary);
    }

    /** 연도 없는 날짜가 연말에서 1·2월로 넘어갔는지 본다. 2월 29일도 달을 알 수 있게 윤년으로 해석한다. */
    private static boolean crossesYear(String value, int year, int firstMonth, LocalDate lastDate) {
        LocalDate day = date(value, 2000, null);
        if (day == null || lastDate == null || value.strip().matches("\\d{4}.*")) {
            return false;
        }
        int month = day.getMonthValue();
        return month <= 2 && firstMonth > month && lastDate.getMonthValue() >= 11
            && LocalDate.of(year, month, 1).isBefore(lastDate);
    }

    /** 앞뒤 잔액이 모두 검산된 줄(surrounded)만 금액 칸이 틀렸다고 본다. 아니면 어느 칸인지 단정할 수 없다. */
    private static Issue mismatch(Row row, Calculation current, boolean explainsNext, boolean surrounded) {
        String field = "balance";
        String suggestion = null;
        if (explainsNext) {
            suggestion = money(current.expected());
        } else if (surrounded && emptyAmount(row.income()) != emptyAmount(row.expense())) {
            boolean income = !emptyAmount(row.income());
            field = income ? "income" : "expense";
            long candidate = income ? current.balance() - current.previous() : current.previous() - current.balance();
            if (candidate > 0) {
                suggestion = money(candidate);
            }
        }
        String message = "%s + %s − %s = %s이지만 적힌 잔액은 %s입니다.".formatted(money(current.previous()),
            money(zero(current.income())), money(zero(current.expense())), money(current.expected()),
            money(current.balance()));
        return new Issue("BALANCE_MISMATCH", field, message, suggestion);
    }

    private static Issue differ(String field, String other) {
        return other.isBlank()
            ? new Issue("READERS_DIFFER", field, "다른 모델은 이 칸을 빈칸으로 봤습니다. 사진을 확인해 주세요.", null)
            : new Issue("READERS_DIFFER", field, "다른 모델이 읽은 글자는 ‘%s’입니다. 사진을 확인해 주세요.".formatted(other), other);
    }

    private static void invalidAmount(List<Issue> issues, String field, String value, Long parsed) {
        if (!valid(value, parsed)) {
            issues.add(new Issue("INVALID_AMOUNT", field, "금액을 해석할 수 없습니다.", null));
        }
    }

    private static boolean valid(String value, Long parsed) {
        return parsed != null || emptyAmount(value);
    }

    private static String money(long amount) {
        return String.format(ROOT, "%,d", amount);
    }

    private static long zero(Long amount) {
        return amount == null ? 0 : amount;
    }
}
