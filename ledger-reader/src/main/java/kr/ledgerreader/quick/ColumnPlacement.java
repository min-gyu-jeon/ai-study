package kr.ledgerreader.quick;

import java.util.Comparator;
import java.util.List;
import java.util.Map;

/** 비스듬한 사진에서 아래로 갈수록 밀리는 만큼을 되돌려, 글자가 어느 제목의 칸인지 정한다. */
final class ColumnPlacement {
    private final List<Map.Entry<String, Word>> columns;
    private final double height;
    private final double drift;
    private final double origin;

    ColumnPlacement(Map<String, Word> columns, List<List<Word>> lines, double height) {
        this.columns = columns.entrySet().stream()
            .sorted(Comparator.comparingDouble(e -> e.getValue().left())).toList();
        this.height = height;
        Word first = this.columns.getFirst().getValue();
        origin = first.centerY();
        // 첫 열의 반복되는 왼쪽 경계에서 가로 이동을 추정한다.
        double anchorRange = this.columns.size() > 1
            ? Math.min(height * 3, (this.columns.get(1).getValue().left() - first.left()) * 0.55) : height;
        var anchors = lines.stream().flatMap(line -> line.stream().min(Comparator.comparingDouble(Word::left)).stream())
            .filter(word -> Math.abs(word.left() - first.left()) < anchorRange
                && Math.abs(word.centerY() - origin) > height * 4)
            .mapToDouble(word -> (word.left() - first.left()) / (word.centerY() - origin)).sorted().toArray();
        drift = anchors.length >= 3 ? anchors[anchors.length / 2] : 0;
    }

    String field(Word word) {
        return column(word).getKey();
    }

    boolean far(Word word) {
        Word title = column(word).getValue();
        return word.left() - shift(word) - title.right() > height * 2;
    }

    private double shift(Word word) {
        return drift * (word.centerY() - origin);
    }

    private Map.Entry<String, Word> column(Word word) {
        double x = word.left() - shift(word);
        var chosen = columns.getFirst();
        for (var column : columns) {
            if (column.getValue().left() <= x + height * 0.55) {
                chosen = column;
            }
        }
        return chosen;
    }
}
