package kr.ledgerreader.quick;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;
import kr.ledgerreader.ledger.Row;

/** 흩어진 글자 묶음을 제목 줄을 기준으로 장부 줄과 칸에 넣는다. 제목 줄을 못 찾으면 추측하지 않는다. */
public final class TableLayout {
    private static final Map<String, String> TITLES = Map.ofEntries(
        Map.entry("날짜", "date"), Map.entry("일자", "date"), Map.entry("월일", "date"),
        Map.entry("항목", "item"), Map.entry("내용", "item"), Map.entry("내역", "item"), Map.entry("적요", "item"),
        Map.entry("품목", "item"), Map.entry("수입", "income"), Map.entry("입금", "income"),
        Map.entry("지출", "expense"), Map.entry("출금", "expense"), Map.entry("잔액", "balance"),
        Map.entry("잔고", "balance"), Map.entry("메모", "memo"), Map.entry("비고", "memo"));
    private static final double UNSURE = 0.8;
    private static final double MAX_TILT = 8;

    private TableLayout() {
    }

    public static List<Row> rows(List<Word> words) {
        if (words.isEmpty()) {
            return List.of();
        }
        double height = words.stream().mapToDouble(Word::height).sorted().toArray()[words.size() / 2];
        var lines = lines(straighten(words, height), height);
        for (int i = 0; i < lines.size(); i++) {
            var columns = columns(lines.get(i));
            if (columns.size() >= 3 && (columns.containsKey("income") || columns.containsKey("expense"))) {
                return lines.subList(i + 1, lines.size()).stream().map(line -> row(line, columns))
                    .filter(row -> !row.item().replace(" ", "").matches("합계|총계|소계|계")
                        && !row.date().replace(" ", "").matches("합계|총계|소계|계"))
                    .limit(300).toList();
            }
        }
        return List.of();
    }

    /** 글자 중심이 가장 가지런히 가로로 놓이는 각도를 찾아 기울기를 없앤다. */
    private static List<Word> straighten(List<Word> words, double height) {
        double best = 0;
        double bestScore = -1;
        for (double tilt = 0; tilt <= MAX_TILT; tilt += 0.25) {
            for (double angle : new double[] {tilt, -tilt}) {
                double[] ys = words.stream().mapToDouble(word -> turn(word, angle).centerY()).sorted().toArray();
                double score = 0;
                for (int i = 0; i < ys.length; i++) {
                    for (int j = i + 1; j < ys.length && ys[j] - ys[i] < height; j++) {
                        score += Math.exp(-Math.pow((ys[j] - ys[i]) / (height * 0.25), 2));
                    }
                }
                if (score > bestScore + 1e-9) {
                    best = angle;
                    bestScore = score;
                }
            }
        }
        double angle = best;
        return words.stream().map(word -> turn(word, angle)).toList();
    }

    private static Word turn(Word word, double degrees) {
        double sin = Math.sin(Math.toRadians(degrees));
        double cos = Math.cos(Math.toRadians(degrees));
        double x = word.centerX() * cos - word.centerY() * sin;
        double y = word.centerX() * sin + word.centerY() * cos;
        double halfWidth = (word.right() - word.left()) / 2;
        double halfHeight = word.height() / 2;
        return new Word(word.text(), x - halfWidth, y - halfHeight, x + halfWidth, y + halfHeight, word.score());
    }

    private static List<List<Word>> lines(List<Word> words, double height) {
        var lines = new ArrayList<List<Word>>();
        double center = 0;
        for (Word word : words.stream().sorted(Comparator.comparingDouble(Word::centerY)).toList()) {
            if (lines.isEmpty() || word.centerY() - center > height * 0.6) {
                lines.add(new ArrayList<>());
            }
            var line = lines.getLast();
            line.add(word);
            center = line.stream().mapToDouble(Word::centerY).average().orElseThrow();
        }
        return lines;
    }

    private static Map<String, Word> columns(List<Word> line) {
        var columns = new LinkedHashMap<String, Word>();
        for (Word word : line) {
            String field = TITLES.get(word.text().replace(" ", ""));
            if (field != null) {
                columns.putIfAbsent(field, word);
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
        if (text.length() != 2 || TITLES.containsKey(text)) {
            return null;
        }
        var fields = TITLES.entrySet().stream()
            .filter(title -> title.getKey().charAt(0) == text.charAt(0) || title.getKey().charAt(1) == text.charAt(1))
            .map(Map.Entry::getValue).distinct().toList();
        return fields.size() == 1 ? fields.getFirst() : null;
    }

    private static Row row(List<Word> line, Map<String, Word> columns) {
        var cells = new LinkedHashMap<String, String>();
        var doubts = new TreeSet<String>();
        for (Word word : line.stream().sorted(Comparator.comparingDouble(Word::left)).toList()) {
            var column = columns.entrySet().stream().min(Comparator
                .comparingDouble((Map.Entry<String, Word> title) -> gap(title.getValue(), word))
                .thenComparingDouble(title -> Math.abs(title.getValue().centerX() - word.centerX())))
                .orElseThrow();
            String field = column.getKey();
            cells.merge(field, word.text(), (first, second) -> first + " " + second);
            // 제목에서 멀면 읽지 못한 다른 열의 글자일 수 있다.
            if (word.score() < UNSURE || gap(column.getValue(), word) > column.getValue().height()) {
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

    private static double gap(Word title, Word word) {
        return Math.max(0, Math.max(title.left() - word.right(), word.left() - title.right()));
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
            if (date.charAt(at) == '1' && month.matches("[1-9]|1[0-2]") && day.matches("[1-9]|[12][0-9]|3[01]")) {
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
