package kr.ledgerreader.quick;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;
import java.util.regex.Pattern;
import kr.ledgerreader.ledger.Row;

/** 흩어진 글자 묶음을 제목 줄을 기준으로 장부 줄과 칸에 넣는다. 제목 줄을 못 찾으면 추측하지 않는다. */
public final class TableLayout {
    private static final Map<String, String> TITLES = Map.ofEntries(
        Map.entry("날짜", "date"), Map.entry("일자", "date"), Map.entry("월일", "date"),
        Map.entry("항목", "item"), Map.entry("내용", "item"), Map.entry("내역", "item"), Map.entry("적요", "item"),
        Map.entry("품목", "item"), Map.entry("수입", "income"), Map.entry("입금", "income"),
        Map.entry("지출", "expense"), Map.entry("출금", "expense"), Map.entry("잔액", "balance"),
        Map.entry("들어온돈", "income"), Map.entry("받은돈", "income"),
        Map.entry("나간돈", "expense"), Map.entry("쓴돈", "expense"), Map.entry("남은돈", "balance"),
        Map.entry("금액", "amount"), Map.entry("거래금액", "amount"),
        Map.entry("잔고", "balance"), Map.entry("메모", "memo"), Map.entry("비고", "memo"));
    private static final double UNSURE = 0.8;
    private static final Pattern DATE_PREFIX = Pattern.compile(
        "^([0-9]{1,2}/[0-9]{1,2}|[0-9]{3,5})(?=[가-힣A-Za-z])");
    private static final Pattern MONEY_PREFIX = Pattern.compile("^[+−–-]?(?:[0-9]{1,3}(?:[,.][0-9]{3})+|[0-9]+)");
    private static final Pattern MONEY_AND_TEXT = Pattern.compile(
        "^([+−–-]?[0-9]{1,3}(?:,[0-9]{3})+)(?=[0-9]{0,2}[가-힣A-Za-z])");
    private static final Pattern JOINED_MONEY = Pattern.compile(
        "^([+−–-]?[0-9]{1,3}(?:,[0-9]{3})+?)([0-9]{1,3}(?:[,.][0-9]{3})+)(.*)$");

    private TableLayout() {
    }

    public static List<Row> rows(List<Word> words) {
        words = words.stream().filter(word -> !word.text().isBlank()).toList();
        if (words.isEmpty()) {
            return List.of();
        }
        double height = words.stream().mapToDouble(Word::height).sorted().toArray()[words.size() / 2];
        var geometry = new LineGeometry(words, height);
        for (var header : geometry.titles(words.stream()
                .filter(word -> titleFragment(word.text().replace(" ", ""))).toList())) {
            var columns = columns(header, height);
            if (columns.size() >= 3 && (columns.containsKey("income") || columns.containsKey("expense")
                    || columns.containsKey("amount"))) {
                var body = words.stream().filter(word -> word.centerY() >
                    geometry.headerY(header, word.centerX()) + height * 0.45).toList();
                var lines = new LineGeometry(body, height).lines();
                var placement = new ColumnPlacement(columns, lines, height);
                return lines.stream().map(line -> row(line, placement)).filter(TableLayout::transaction)
                    .limit(300).toList();
            }
        }
        return BalanceLayout.infer(geometry.lines(), height);
    }

    static boolean transaction(Row row) {
        return !row.date().replace(" ", "").matches("합계|총계|소계|계")
            && !row.item().replace(" ", "").matches("합계|총계|소계|계")
            && (!row.date().isBlank() || !row.item().isBlank()
                || Row.MONEY.stream().anyMatch(field -> !row.get(field).isBlank()));
    }

    private static boolean titleFragment(String text) {
        return !text.isBlank() && (TITLES.keySet().stream().anyMatch(title -> title.contains(text))
            || similarTitle(text) != null);
    }

    private static Map<String, Word> columns(List<Word> line, double height) {
        var columns = new LinkedHashMap<String, Word>();
        var ordered = line.stream().sorted(Comparator.comparingDouble(Word::left)).toList();
        for (int i = 0; i < ordered.size(); i++) {
            Word first = ordered.get(i);
            String text = first.text().replace(" ", "");
            for (int j = i; j < Math.min(i + 3, ordered.size()); j++) {
                Word last = ordered.get(j);
                if (j > i) {
                    if (last.left() - ordered.get(j - 1).right() > height * 0.75) {
                        break;
                    }
                    text += last.text().replace(" ", "");
                }
                String field = TITLES.get(text);
                if (field != null) {
                    columns.putIfAbsent(field, new Word(text, first.left(), Math.min(first.top(), last.top()),
                        last.right(), Math.max(first.bottom(), last.bottom()), Math.min(first.score(), last.score())));
                }
            }
        }
        if (columns.size() >= 2) {
            for (Word word : line) {
                String field = similarTitle(word.text().replace(" ", ""));
                if (field != null) {
                    columns.putIfAbsent(field, word);
                }
            }
        }
        return columns;
    }

    /** 두 글자 제목에서 한 글자를 잘못 읽었을 때(간액), 뜻이 하나로 정해지면 그 제목으로 본다. */
    private static String similarTitle(String text) {
        if (!text.matches("[가-힣]{2}") || TITLES.containsKey(text)) {
            return null;
        }
        var fields = TITLES.entrySet().stream()
            .filter(title -> title.getKey().length() == 2 && !title.getValue().equals("amount"))
            .filter(title -> title.getKey().charAt(0) == text.charAt(0) || title.getKey().charAt(1) == text.charAt(1))
            .map(Map.Entry::getValue).distinct().toList();
        return fields.size() == 1 ? fields.getFirst() : null;
    }

    static List<Word> split(Word word) {
        String text = word.text();
        var joined = JOINED_MONEY.matcher(text);
        if (joined.matches() && !joined.group(3).matches("[0-9,.].*")) {
            int end = joined.end(2);
            var parts = new ArrayList<Word>();
            parts.add(slice(word, 0, joined.end(1)));
            parts.add(slice(word, joined.end(1), end));
            if (end < text.length()) {
                parts.add(slice(word, end, text.length()));
            }
            return parts;
        }
        var date = DATE_PREFIX.matcher(text);
        var money = MONEY_PREFIX.matcher(text);
        var grouped = MONEY_AND_TEXT.matcher(text);
        int end = 0;
        if (date.find()) {
            end = date.end();
        } else if (grouped.find()) {
            end = grouped.end();
        } else if (money.find() && text.substring(money.end()).matches("[가-힣A-Za-z].*")) {
            end = money.end();
        }
        return end == 0 ? List.of(word) : List.of(slice(word, 0, end), slice(word, end, text.length()));
    }

    private static Word slice(Word word, int start, int end) {
        double unit = (word.right() - word.left()) / word.text().length();
        return new Word(word.text().substring(start, end), word.left() + start * unit, word.top(),
            word.left() + end * unit, word.bottom(), word.score());
    }

    static Row row(List<Word> line, ColumnPlacement placement) {
        var cells = new LinkedHashMap<String, String>();
        var doubts = new TreeSet<String>();
        if (line.stream().anyMatch(word -> word.text().matches("이월|전기이월")) &&
                line.stream().noneMatch(word -> word.text().matches("[0-9/]{3,5}"))) {
            return new Row("", "", "", "", "", "", List.of(), false);
        }
        for (Word word : line.stream().flatMap(word -> split(word).stream())
                .sorted(Comparator.comparingDouble(Word::left)).toList()) {
            if (word.text().matches("[·'|]+")) {
                continue;
            }
            String field = placement.field(word);
            String value = word.text();
            if (field.equals("amount")) {
                field = value.matches("^[-−–].*") ? "expense" : "income";
                if (value.matches("^[+−–-].*")) {
                    value = value.substring(1).strip();
                } else {
                    doubts.add(field);
                }
            }
            cells.merge(field, value, (first, second) -> first + " " + second);
            if (word.score() < UNSURE || placement.far(word)) {
                doubts.add(field);
            }
        }
        String date = cells.getOrDefault("date", "");
        String fixed = restoreSlash(date);
        if (!fixed.equals(date)) {
            doubts.add("date");
        }
        cells.put("date", fixed);
        return new Row(cell(cells, "date"), cell(cells, "item"), cell(cells, "income"), cell(cells, "expense"),
            cell(cells, "balance"), cell(cells, "memo"), List.copyOf(doubts), false);
    }

    /** 이 모델은 날짜의 빗금을 1로 읽곤 한다(12/1이 1211). 해석이 하나뿐일 때만 되돌린다. */
    static String restoreSlash(String date) {
        if (!date.matches("[0-9]{3,5}")) {
            return date;
        }
        var readings = new TreeSet<String>();
        for (int at = 1; at <= 2 && at < date.length() - 1; at++) {
            String month = date.substring(0, at);
            String day = date.substring(at + 1);
            if (date.charAt(at) == '1' && month.matches("0?[1-9]|1[0-2]") && day.matches("0?[1-9]|[12][0-9]|3[01]")) {
                readings.add(month + "/" + day);
            }
        }
        return readings.size() == 1 ? readings.first() : date;
    }

    private static String cell(Map<String, String> cells, String field) {
        String text = cells.getOrDefault(field, "");
        return text.substring(0, Math.min(text.length(), Row.limit(field)));
    }
}
