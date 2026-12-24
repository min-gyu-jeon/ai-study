package kr.ledgerreader;

import java.time.LocalDate;
import java.util.List;
import kr.ledgerreader.check.LedgerCheck;
import kr.ledgerreader.ledger.Row;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import static org.assertj.core.api.Assertions.assertThat;

class CheckTest {
    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
        "₩ 1,234원|1234", "(1,000)|-1000", "△20|-20", "−5|-5", "▲3|-3",
        "1,23|", "1000000000000|", "1.0|", "-|", "''|"
    })
    void amount(String input, Long expected) {
        assertThat(LedgerCheck.amount(input)).isEqualTo(expected);
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
        "2024-02-29|2024-02-29", "2024.02.29|2024-02-29", "2024/02/29|2024-02-29",
        "2024년 2월 29일|2024-02-29", "2/29|2024-02-29", "2.29|2024-02-29",
        "02-29|2024-02-29", "2월 29일|2024-02-29", "2/30|", "〃|2024-01-01"
    })
    void date(String input, String expected) {
        var previous = LocalDate.of(2024, 1, 1);
        assertThat(LedgerCheck.date(input, 2024, previous))
            .isEqualTo(expected == null ? null : LocalDate.parse(expected));
    }

    @Test
    void balanceErrorDoesNotPropagate() {
        var result = LedgerCheck.run(2024, "100", List.of(row("10", "", "180"), row("10", "", "120")));
        assertThat(result.rows().get(0).issues().getFirst().suggestion()).isEqualTo("110");
        assertThat(result.rows().get(1).issues()).isEmpty();
    }

    @Test
    void wrongIncomeAndExpense() {
        var income = LedgerCheck.run(2024, "100", List.of(row("90", "", "110"), row("", "", "110")));
        var expense = LedgerCheck.run(2024, "100", List.of(row("", "90", "80"), row("", "", "80")));
        assertThat(income.rows().getFirst().issues().getFirst().suggestion()).isEqualTo("10");
        assertThat(expense.rows().getFirst().issues().getFirst().suggestion()).isEqualTo("20");
    }

    @Test
    void doesNotGuessWithoutVerifiedNeighbours() {
        var unknownStart = LedgerCheck.run(2024, "",
            List.of(row("", "", "500"), row("", "90", "80"), row("", "", "80")));
        var lastRow = LedgerCheck.run(2024, "100", List.of(row("", "90", "80")));
        assertThat(unknownStart.rows().get(1).issues().getFirst().suggestion()).isNull();
        assertThat(lastRow.rows().getFirst().issues().getFirst().suggestion()).isNull();
    }

    @Test
    void gapsOpeningAndRecovery() {
        var rows = List.of(row("10", "", "110"), row("10", "", ""), row("10", "", "130"),
            row("?", "", "140"), row("10", "", "150"), row("10", "", "160"));
        assertThat(LedgerCheck.run(2024, "100", rows).summary().verified()).isEqualTo(4);
        assertThat(LedgerCheck.run(2024, "", rows).summary().verified()).isEqualTo(3);
    }

    @Test
    void checkedAndDoubts() {
        var rows = List.of(new Row("", "", "10", "", "110", "", List.of("income", "item"), false),
            new Row("?", "", "?", "", "120", "", List.of("income", "item"), true));
        var result = LedgerCheck.run(2024, "100", rows);
        assertThat(result.rows().getFirst().issues()).extracting(LedgerCheck.Issue::field).containsExactly("item");
        assertThat(result.rows().getLast().issues()).extracting(LedgerCheck.Issue::code)
            .containsExactly("INVALID_DATE", "INVALID_AMOUNT");
    }

    @Test
    void consecutiveErrorsWithoutCorrection() {
        var result = LedgerCheck.run(2024, "100", List.of(row("10", "", "180"), row("10", "", "250")));
        assertThat(result.summary().needsReview()).isEqualTo(2);
        assertThat(result.rows().getFirst().issues().getFirst().suggestion()).isNull();
    }

    private Row row(String income, String expense, String balance) {
        return new Row("", "", income, expense, balance, "", List.of(), false);
    }
}
