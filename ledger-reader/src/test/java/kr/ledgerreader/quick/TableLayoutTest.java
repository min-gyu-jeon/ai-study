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
    @CsvSource({"02103,02/03", "10103,10/03", "11103,11/03", "1211,12/1", "12110,12/10",
        "315,3/5", "1115,1115", "12/3,12/3", "2026,2026"})
    void restoresSlashOnlyWhenUnambiguous(String read, String expected) {
        assertThat(TableLayout.restoreSlash(read)).isEqualTo(expected);
    }

    @Test
    void splitsTitlesAndSignedAmountsAndIgnoresOpeningAndBlankLines() {
        var words = table(0, "||||이월|240,000", "월일|적요|금액||남은돈|비고",
            "02103|판매|+1,000||241,000|", " ", "|구매|−500||240,500|", "|판매|250||240,750|");
        var rows = TableLayout.rows(words);
        assertThat(rows).hasSize(3);
        assertThat(rows.get(0).income()).isEqualTo("1,000");
        assertThat(rows.get(1).expense()).isEqualTo("500");
        assertThat(rows.get(2).income()).isEqualTo("250");
        assertThat(rows.get(2).doubts()).contains("income");

        words = table(0, "월일|적요|||남은돈|비고", "02103|판매|1,000||241,000|");
        words.add(new Word("들어온", 500, 0, 560, 40, 0.99));
        words.add(new Word("돈", 567, 0, 590, 40, 0.99));
        words.add(new Word("나간 돈", 700, 0, 790, 40, 0.99));
        assertThat(TableLayout.rows(words).getFirst().income()).isEqualTo("1,000");
    }

    @Test
    void verifiesHeaderlessColumnsAcrossRows() {
        var rows = TableLayout.rows(table(0, "03/01|판매|1,000||2,000|",
            "03/02|구입||300|1,700|", "03/03|판매|200||1,900|", "03/04|구입||500|1,400|",
            "03/05|판매|100||1,500|"));
        assertThat(rows).hasSize(5);
        assertThat(rows.get(1).expense()).isEqualTo("300");
        assertThat(rows.get(4).balance()).isEqualTo("1,500");
        assertThat(TableLayout.rows(table(0, "03/01|판매|1,000||2,000|",
            "03/02|구입||300|2,200|", "03/03|판매|200||1,900|", "03/04|구입||500|900|",
            "03/05|판매|100||1,500|"))).isEmpty();
    }

    @Test
    void separatesMergedCellsAndKeepsReversedColumnsWithMissingDates() {
        var words = table(0, "날짜|적요|지출|수입|잔액|메모", "|||60,600||", "||50||3,060,550|");
        words.add(new Word("08103포장매출", 0, 80, 360, 120, 0.99));
        words.add(new Word("3,060,600대신탁", 900, 80, 1170, 120, 0.99));
        var rows = TableLayout.rows(words);
        assertThat(rows).hasSize(2);
        assertThat(rows.getFirst().date()).isEqualTo("08/03");
        assertThat(rows.getFirst().item()).isEqualTo("포장매출");
        assertThat(rows.getFirst().balance()).isEqualTo("3,060,600");
        assertThat(rows.getFirst().memo()).isEqualTo("대신탁");
        assertThat(rows.getLast().date()).isEmpty();
        assertThat(rows.getLast().expense()).isEqualTo("50");
    }

    @Test
    void groupsRowsWithDifferentSlopesAndDriftingColumns() {
        var words = table(0, "날짜|항목|수입|지출|잔액|메모");
        for (int row = 1; row <= 9; row++) {
            String[] values = {"08/03", "판매", "1,000", "", "2,000", "카드"};
            for (int column = 0; column < values.length; column++) {
                if (!values[column].isEmpty()) {
                    double x = LEFT[column] - row * 5;
                    double y = row * 95 + (LEFT[column] - 550) * (0.06 - row * 0.013);
                    words.add(new Word(values[column], x, y, x + 90, y + 40, 0.99));
                }
            }
        }
        var rows = TableLayout.rows(words);
        assertThat(rows).hasSize(9).allSatisfy(row -> {
            assertThat(row.income()).isEqualTo("1,000");
            assertThat(row.balance()).isEqualTo("2,000");
        });
    }

    @Test
    void keepsDenseRowsWithoutBalanceColumn() {
        var words = table(0, "날짜|항목|수입|지출||메모");
        for (int row = 1; row <= 25; row++) {
            double top = row * 52;
            words.add(new Word("02/03", 0, top, 90, top + 40, 0.99));
            words.add(new Word("판매", 200, top, 290, top + 40, 0.99));
            words.add(new Word("1,000", 570, top, 690, top + 40, 0.99));
            words.add(new Word("카드", 1100, top, 1190, top + 40, 0.99));
        }
        assertThat(TableLayout.rows(words)).hasSize(25).allSatisfy(row -> {
            assertThat(row.income()).isEqualTo("1,000");
            assertThat(row.balance()).isEmpty();
        });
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
