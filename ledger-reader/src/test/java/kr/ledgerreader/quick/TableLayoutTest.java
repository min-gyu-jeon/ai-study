package kr.ledgerreader.quick;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class TableLayoutTest {
    private static final double[] LEFT = {0, 200, 500, 700, 900, 1100};

    @Test
    void placesTiltedWordsAndMisreadTitle() {
        var rows = TableLayout.rows(table(4, "날짜|내용|입금|출금|간액|비고",
            "1211|이월|||1,000|", "|우유||300|700|상회", "1213|매출|500||1,200|", "||합계|||", "|합계|500|300||"));
        assertThat(rows).hasSize(4);
        assertThat(rows.get(0).date()).isEqualTo("12/1");
        assertThat(rows.get(0).doubts()).containsExactly("date");
        assertThat(rows.get(0).balance()).isEqualTo("1,000");
        assertThat(rows.get(1).expense()).isEqualTo("300");
        assertThat(rows.get(1).memo()).isEqualTo("상회");
        assertThat(rows.get(2).income()).isEqualTo("500");
    }

    @Test
    void doesNotGuessWithoutTitles() {
        assertThat(TableLayout.rows(List.of())).isEmpty();
        assertThat(TableLayout.rows(table(0, "12/1|우유||300|700|"))).isEmpty();
    }

    @Test
    void marksWordsFarFromAnyTitle() {
        var row = TableLayout.rows(table(0, "날짜|내용|입금|||", "12/1|이월|||1,000|")).getFirst();
        assertThat(row.income()).isEqualTo("1,000");
        assertThat(row.doubts()).containsExactly("income");
    }

    @ParameterizedTest
    @CsvSource({"1211,12/1", "12110,12/10", "315,3/5", "1115,1115", "12/3,12/3", "2026,2026"})
    void restoresSlashOnlyWhenUnambiguous(String read, String expected) {
        assertThat(TableLayout.restoreSlash(read)).isEqualTo(expected);
    }

    private List<Word> table(double tilt, String... lines) {
        var words = new ArrayList<Word>();
        for (int y = 0; y < lines.length; y++) {
            String[] cells = lines[y].split("\\|", -1);
            for (int x = 0; x < cells.length; x++) {
                if (!cells[x].isEmpty()) {
                    double top = y * 80 + LEFT[x] * Math.tan(Math.toRadians(tilt));
                    words.add(new Word(cells[x], LEFT[x], top, LEFT[x] + 90, top + 40, 0.99));
                }
            }
        }
        return words;
    }
}
