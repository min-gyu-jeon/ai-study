package kr.ledgerreader;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import kr.ledgerreader.check.CrossCheck;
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

    @Test
    void crossCheckAlignsRowsAndKeepsValues() {
        var precise = List.of(full("12/1", "우유 1개", "", "300", "700"), full("12/2", "버터", "", "100", "600"));
        var other = List.of(full("12/1", "우유1개", "", "300", "1700"), full("12/1", "설탕", "", "50", ""),
            full("12-2", "비터", "", "100원", "600"));
        var result = CrossCheck.compare(precise, other);
        assertThat(result.missed()).isEqualTo(1);
        assertThat(result.rows()).extracting(Row::item).containsExactly("우유 1개", "버터");
        assertThat(result.rows().get(0).alternatives()).isEqualTo(Map.of("balance", "1700"));
        assertThat(result.rows().get(1).alternatives()).isEqualTo(Map.of("item", "비터"));
    }

    @Test
    void differentReadingIsHiddenOnlyByVerifiedAmount() {
        var row = full("12/1", "버터", "", "10", "90").withAlternatives(Map.of("item", "비터", "expense", "70"));
        var verified = LedgerCheck.run(2026, "100", List.of(row)).rows().getFirst().issues();
        var unknown = LedgerCheck.run(2026, "", List.of(row)).rows().getFirst().issues();
        assertThat(verified).extracting(LedgerCheck.Issue::suggestion).containsExactly("비터");
        assertThat(unknown).extracting(LedgerCheck.Issue::field).containsExactly("item", "expense");
    }

    @Test
    void consistentButDifferentAmountsStayVisible() {
        var row = full("12/1", "매출", "100", "", "100").withAlternatives(Map.of("income", "1000", "balance", "1000"));
        var result = LedgerCheck.run(2026, "0", List.of(row)).rows().getFirst();
        assertThat(result.verified()).isTrue();
        assertThat(result.issues()).extracting(LedgerCheck.Issue::field).containsExactly("income", "balance");
    }

    @Test
    void crossCheckPrefersContentOverSharedDate() {
        var other = List.of(full("1/2", "간식", "", "50", ""), full("1/3", "회비", "", "110", ""));
        var result = CrossCheck.compare(List.of(full("1/2", "회비", "", "100", "")), other);
        assertThat(result.rows().getFirst().alternatives()).isEqualTo(Map.of("date", "1/3", "expense", "110"));
        assertThat(result.missed()).isEqualTo(1);
    }

    private Row full(String date, String item, String income, String expense, String balance) {
        return new Row(date, item, income, expense, balance, "", List.of(), false);
    }

    private Row row(String income, String expense, String balance) {
        return new Row("", "", income, expense, balance, "", List.of(), false);
    }
}
