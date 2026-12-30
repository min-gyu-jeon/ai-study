package kr.ledgerreader;

import java.io.ByteArrayInputStream;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import kr.ledgerreader.check.BalanceColumns;
import kr.ledgerreader.check.CrossCheck;
import kr.ledgerreader.check.SignedAmounts;
import kr.ledgerreader.check.LedgerCheck;
import kr.ledgerreader.export.LedgerExport;
import kr.ledgerreader.ledger.Row;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import tools.jackson.databind.ObjectMapper;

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
    void swappedAmountsStayVisibleWhenVerified() {
        var row = full("12/1", "회비", "10", "", "110").withAlternatives(Map.of("income", "", "expense", "10"));
        var checked = LedgerCheck.run(2026, "100", List.of(row)).rows().getFirst();
        assertThat(checked.verified()).isTrue();
        assertThat(checked.issues()).extracting(LedgerCheck.Issue::code)
            .containsExactly("READERS_DIFFER", "READERS_DIFFER");
        assertThat(checked.issues()).extracting(LedgerCheck.Issue::field).containsExactly("income", "expense");
        assertThat(checked.issues()).extracting(LedgerCheck.Issue::suggestion).containsExactly(null, "10");
    }

    @Test
    void checkedMismatchDoesNotHideNextMismatch() {
        var first = new Row("1/1", "", "10", "", "180", "", List.of(), true);
        var rows = LedgerCheck.run(2024, "100", List.of(first, row("10", "", "120"))).rows();
        assertThat(rows.getFirst().issues()).isEmpty();
        assertThat(rows.getLast().issues()).extracting(LedgerCheck.Issue::code).containsExactly("BALANCE_MISMATCH");
    }

    @Test
    void unverifiedRowsInSummaryAndExport() throws Exception {
        var result = LedgerCheck.run(2024, "", List.of(
            full("1/1", "회비", "10", "", ""), row("", "", "100"), row("10", "", "110"),
            new Row("", "", "10", "", "", "", List.of(), true),
            row("?", "", ""), full("", "메모", "", "", "")));
        var summary = new ObjectMapper().valueToTree(result.summary());
        assertThat(summary.path("unverified").asInt()).isEqualTo(2);
        var bytes = new LedgerExport().write(result);
        try (var book = new XSSFWorkbook(new ByteArrayInputStream(bytes))) {
            var sheet = book.getSheetAt(0);
            assertThat(sheet.getRow(1).getCell(6).getStringCellValue()).isEqualTo("검산 못 함");
            assertThat(sheet.getRow(2).getCell(6).getStringCellValue()).isEqualTo("검산 못 함");
            assertThat(sheet.getRow(3).getCell(6).getStringCellValue()).isEqualTo("검산 맞음");
            assertThat(sheet.getRow(4).getCell(6).getStringCellValue()).isEqualTo("직접 확인");
            assertThat(sheet.getRow(5).getCell(6).getStringCellValue()).doesNotContain("검산 못 함");
            assertThat(sheet.getRow(6).getCell(6).getStringCellValue()).isEmpty();
        }
    }

    @Test
    void openingBalancePreventsIncorrectSignSplit() {
        var rows = List.of(row("", "-100", "1100"), row("+50", "", "1150"));
        assertThat(SignedAmounts.split("1000", rows)).isEqualTo(rows);
    }

    @Test
    void explicitYearAllowsAnotherRollover() {
        var dates = List.of("12/31", "1/2", "", "2월 3일", "2024-12-31", "1/4");
        var rows = LedgerCheck.run(2024, "", dates.stream().map(d -> full(d, "회비", "", "", "")).toList()).rows();
        assertThat(rows).extracting(LedgerCheck.CheckedRow::date).containsExactly(
            LocalDate.of(2024, 12, 31), LocalDate.of(2025, 1, 2),
            LocalDate.of(2025, 1, 2), LocalDate.of(2025, 2, 3),
            LocalDate.of(2024, 12, 31), LocalDate.of(2025, 1, 4));
        assertThat(rows.get(1).issues()).extracting(LedgerCheck.Issue::code).containsExactly("YEAR_CHANGED");
        assertThat(rows.get(1).issues().getFirst().message()).contains("2025");
        assertThat(rows.get(2).issues()).isEmpty();
        assertThat(rows.get(3).issues()).isEmpty();
        assertThat(rows.get(4).issues()).extracting(LedgerCheck.Issue::code).containsExactly("DATE_ORDER");
        assertThat(rows.get(5).issues()).extracting(LedgerCheck.Issue::code).containsExactly("YEAR_CHANGED");

        var january = LedgerCheck.run(2024, "", List.of(full("1/1", "", "", "", ""),
            full("12/2", "", "", "", ""), full("1/3", "", "", "", ""))).rows().getLast();
        assertThat(january.date()).isEqualTo(LocalDate.of(2024, 1, 3));
        assertThat(january.issues()).extracting(LedgerCheck.Issue::code).containsExactly("DATE_ORDER");
    }

    @Test
    void yearDoesNotChangeWhenDatesAreAlreadyInOrder() {
        var rows = LedgerCheck.run(2027, "", List.of(full("2026-12-31", "회비", "", "", ""),
            full("1/2", "간식", "", "", ""))).rows();
        assertThat(rows.getLast().date()).isEqualTo(LocalDate.of(2027, 1, 2));
        assertThat(rows.getLast().issues()).isEmpty();
    }

    @Test
    void leapDayAfterYearChangeUsesTheNewYear() {
        var days = List.of(full("12/31", "", "", "", ""), full("2/29", "", "", "", ""));
        var leap = LedgerCheck.run(2023, "", days).rows().getLast();
        assertThat(leap.date()).isEqualTo(LocalDate.of(2024, 2, 29));
        assertThat(leap.issues()).extracting(LedgerCheck.Issue::code).containsExactly("YEAR_CHANGED");
        var missing = LedgerCheck.run(2024, "", days).rows().getLast();
        assertThat(missing.date()).isNull();
        assertThat(missing.issues()).extracting(LedgerCheck.Issue::code).containsExactly("INVALID_DATE");
    }

    @Test
    void unsignedTotalDoesNotMakeSignedLedgerMixed() {
        var rows = SignedAmounts.split("", List.of(full("1/1", "회비", "+100", "", ""),
            full("1/2", "간식", "-20", "", ""), full("", "합계", "80", "", "")));
        assertThat(rows).extracting(Row::expense).containsExactly("", "20", "");
        assertThat(rows.get(1).doubts()).isEmpty();
    }

    @Test
    void partialSignSplitDoesNotBreakVerifiedRows() {
        var rows = List.of(full("1/1", "가", "", "+10", "90"), full("1/2", "나", "", "-20", "70"),
            full("1/3", "다", "", "5", ""));
        assertThat(SignedAmounts.split("100", rows)).isEqualTo(rows);
    }

    @Test
    void missedRowsIncludeSingleReadableAmount() {
        var draft = List.of(row("0", "", ""), row("", "-100", ""), row("", "", "₩ 1,200"),
            row("?", "", ""), row("", "-", ""), full("", "메모", "", "", ""), full("1/1", "회비", "", "", ""));
        assertThat(CrossCheck.compare(List.of(), draft).missed()).isEqualTo(4);
    }

    @Test
    void missingDateOnlyOnFirstUndatedContentRow() {
        var result = LedgerCheck.run(2024, "", List.of(row("", "", ""), full("", "회비", "", "", ""),
            row("10", "", ""), full("1/2", "간식", "", "", ""), row("", "5", "")));
        var rows = result.rows();
        assertThat(rows.getFirst().issues()).isEmpty();
        assertThat(rows.get(1).issues()).extracting(LedgerCheck.Issue::code).containsExactly("MISSING_DATE");
        assertThat(rows.get(1).issues().getFirst().field()).isEqualTo("date");
        assertThat(rows.get(2).issues()).isEmpty();
        assertThat(rows.getLast().date()).isEqualTo(LocalDate.of(2024, 1, 2));
        assertThat(rows.getLast().issues()).isEmpty();
        assertThat(result.summary().blocked()).isZero();
        assertThat(LedgerCheck.run(2024, "", List.of(full("?", "", "", "", ""), row("10", "", "")))
            .rows().getLast().issues()).isEmpty();
    }

    @Test
    void balanceErrorDoesNotPropagate() {
        var result = LedgerCheck.run(2024, "100", List.of(full("1/1", "", "10", "", "180"), row("10", "", "120")));
        assertThat(result.rows().get(0).issues().getFirst().suggestion()).isEqualTo("110");
        assertThat(result.rows().get(1).issues()).isEmpty();
    }

    @Test
    void wrongIncomeAndExpense() {
        var income = LedgerCheck.run(2024, "100", List.of(full("1/1", "", "90", "", "110"), row("", "", "110")));
        var expense = LedgerCheck.run(2024, "100", List.of(full("1/1", "", "", "90", "80"), row("", "", "80")));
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
        var rows = List.of(new Row("1/1", "", "10", "", "110", "", List.of("income", "item"), false),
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

    @Test
    void slashReadAsOneIsNotADifferentDate() {
        assertThat(differences(full("02/03", "우유", "", "300", "700"), full("02103", "우유", "", "300", "700")))
            .isEmpty();
        assertThat(differences(full("12/1", "우유", "", "300", "700"), full("1211", "우유", "", "300", "700")))
            .isEmpty();
        assertThat(differences(full("02/03", "우유", "", "300", "700"), full("02108", "우유", "", "300", "700")))
            .containsOnlyKeys("date");
    }

    @Test
    void textPlacedInAnotherColumnIsNotADifferentReading() {
        var row = new Row("08/03", "포장 매출", "", "300", "3,060,600", "대신닭", List.of(), false);
        var joined = new Row("", "08103포장매출", "", "300", "", "3,060,600대신탁", List.of(), false);
        assertThat(differences(row, joined)).isEqualTo(Map.of("memo", "대신탁"));
        assertThat(differences(full("12/1", "항목", "", "300", ""), full("12/1", "다른 항목", "", "300", "")))
            .isEqualTo(Map.of("item", "다른 항목"));
        var noBalance = full("12/1", "리본", "", "2,100", "");
        var shifted = new Row("12/1", "리본", "", "", "", "2,100", List.of(), false);
        assertThat(differences(noBalance, shifted)).isEmpty();
    }

    @Test
    void moneyInTheOtherMoneyColumnOrWithOtherDigitsStaysDifferent() {
        assertThat(differences(full("12/1", "우유", "300", "", ""), full("12/1", "우유", "", "300", "")))
            .isEqualTo(Map.of("income", "", "expense", "300"));
        var longer = new Row("12/1", "우유", "", "", "700", "1,300", List.of(), false);
        assertThat(differences(full("12/1", "우유", "", "300", "700"), longer)).containsKey("expense");
        assertThat(differences(new Row("12/1", "우유", "", "300", "700", "한다", List.of(), false),
            full("12/1", "우유", "", "300", "700"))).isEqualTo(Map.of("memo", ""));
    }

    @Test
    void signedSingleColumnBecomesIncomeAndExpense() {
        var rows = SignedAmounts.split("86,000", List.of(full("5/3", "회비", "+54,000", "", "140,000"),
            full("5/4", "간식", "", "-13,000", "127,000"), full("5/5", "현수막", "-7,000", "", "120,000")));
        assertThat(rows).extracting(Row::income).containsExactly("54,000", "", "");
        assertThat(rows).extracting(Row::expense).containsExactly("", "13,000", "7,000");
        assertThat(LedgerCheck.run(2026, "86,000", rows).summary().verified()).isEqualTo(3);
    }

    @Test
    void singleRefundIsNotTreatedAsSignedLedger() {
        var refund = List.of(full("5/3", "우유", "", "3,000", ""), full("5/4", "환불", "", "-1,000", ""));
        assertThat(SignedAmounts.split("", refund)).isEqualTo(refund);
        assertThat(LedgerCheck.amount("+54,000")).isEqualTo(54000);
        assertThat(LedgerCheck.amount("+-5")).isNull();
    }

    @Test
    void realDifferencesAreNotHiddenByAgreeingCells() {
        assertThat(differences(full("1/2", "우유", "", "300", ""), full("1/2", "우유", "", "-300", "")))
            .isEqualTo(Map.of("expense", "-300"));
        assertThat(differences(new Row("1/2", "우유", "", "300", "", "예산 300", List.of(), false),
            new Row("1/2", "우유", "", "500", "", "예산 300", List.of(), false))).isEqualTo(Map.of("expense", "500"));
        assertThat(differences(new Row("1/2", "카드", "", "300", "", "취소", List.of(), false),
            new Row("1/2", "카드", "", "300", "", "카드 취소", List.of(), false))).isEqualTo(Map.of("memo", "카드 취소"));
        assertThat(differences(full("1/2", "우유", "", "300", ""),
            new Row("1/2", "우유", "", "800", "", "예산 300", List.of(), false))).containsEntry("expense", "800");
        assertThat(differences(full("1/2", "우유", "", "300", ""), full("1/2", "우유", "", "300.50", "")))
            .isEqualTo(Map.of("expense", "300.50"));
        assertThat(differences(full("1/23", "우유", "", "300", ""), full("123", "우유", "", "300", "")))
            .containsOnlyKeys("date");
    }

    @Test
    void severalRefundsKeepTheirSignAndDoubtsFollowMovedAmounts() {
        var refunds = List.of(full("5/3", "이월", "", "", "10,000"), full("5/4", "환불", "", "-1,000", "11,000"),
            full("5/5", "취소", "", "-2,000", "13,000"));
        assertThat(SignedAmounts.split("", refunds)).isEqualTo(refunds);
        var onePlus = List.of(full("5/3", "이월", "", "", "1,000"), full("5/4", "매출", "+100", "", "1,100"),
            full("5/5", "환불", "", "-30", "1,130"));
        assertThat(SignedAmounts.split("", onePlus)).isEqualTo(onePlus);
        var minusOnly = List.of(full("5/3", "회비", "10,000", "", "10,000"),
            full("5/4", "간식", "", "-1,000", "9,000"), full("5/5", "현수막", "", "-2,000", "7,000"));
        assertThat(SignedAmounts.split("", minusOnly)).extracting(Row::expense).containsExactly("", "1,000", "2,000");
        var doubted = new Row("5/4", "간식", "-50", "", "", "", List.of("income"), false);
        assertThat(SignedAmounts.split("", List.of(full("5/3", "회비", "+100", "", ""), doubted)).get(1).doubts())
            .containsExactly("expense");
    }

    @Test
    void movesAmountsBetweenColumnsOnlyWhenBalancesProveIt() {
        var rows = List.of(full("7/5", "포장", "", "45,000", "825,000"), full("7/6", "점심", "", "78,000", "903,000"),
            full("7/7", "가스비", "", "16,000", "887,000"), full("7/8", "저녁", "", "6,000", "893,000"));
        var placed = BalanceColumns.place("780,000", rows);
        assertThat(placed.moved()).isEqualTo(3);
        assertThat(placed.rows()).extracting(Row::income).containsExactly("45,000", "78,000", "", "6,000");
        assertThat(placed.rows()).extracting(Row::expense).containsExactly("", "", "16,000", "");
        assertThat(BalanceColumns.place("", rows)).isEqualTo(new BalanceColumns.Result(rows, 0));
    }

    @Test
    void totalsAreExcludedUntilChecked() {
        for (var total : List.of(full("누 계", "항목", "?", "5", "999"), full("1/1", "합 계", "100", "5", "999"))) {
            var result = LedgerCheck.run(2024, "100", List.of(full("12/31", "회비", "10", "", "110"),
                total, full("", "간식", "", "5", "105")));
            assertThat(result.rows().get(1).issues()).extracting(LedgerCheck.Issue::code).containsExactly("TOTAL_ROW");
            assertThat(result.rows().getLast().date()).isEqualTo(LocalDate.of(2024, 12, 31));
            assertThat(result.rows().getLast().verified()).isTrue();
            assertThat(result.summary().blocked()).isEqualTo(1);
            assertThat(result.summary().income()).isEqualTo(10);
            assertThat(result.summary().expense()).isEqualTo(5);
            assertThat(result.summary().lastBalance()).isEqualTo(105L);
        }
        var checked = new Row("1/1", "계", "10", "", "110", "", List.of(), true);
        assertThat(LedgerCheck.run(2024, "100", List.of(checked)).summary().verified()).isEqualTo(1);
    }

    @Test
    void mixedSignsKeepPossibleRefundsInPlace() {
        var rows = SignedAmounts.split("", List.of(row("+100", "", ""), row("", "50", ""), row("", "-20", "")));
        assertThat(rows.getFirst().income()).isEqualTo("100");
        assertThat(rows.getLast().expense()).isEqualTo("-20");
        assertThat(rows.getLast().doubts()).containsExactly("expense");
    }

    @Test
    void verifiedDifferencesRequireTwoAmountsAndAtLeastOneReading() {
        var source = full("1/2", "회비", "10", "", "110");
        var other = source.withAlternatives(Map.of("income", "", "balance", "100"));
        var issues = LedgerCheck.run(2024, "100", List.of(other)).rows().getFirst().issues();
        assertThat(issues).extracting(LedgerCheck.Issue::field).containsExactly("income", "balance");
        var blank = source.withAlternatives(Map.of("income", "", "balance", ""));
        assertThat(LedgerCheck.run(2024, "100", List.of(blank)).rows().getFirst().issues()).isEmpty();
    }

    @Test
    void explicitYearAnchorsFollowingDatesWithinOneYear() {
        var dates = List.of("12/31", "2025-01-01", "1/2");
        var rows = LedgerCheck.run(2024, "", dates.stream().map(d -> full(d, "회비", "", "", "")).toList()).rows();
        assertThat(rows.getLast().date()).isEqualTo(LocalDate.of(2025, 1, 2));
        assertThat(rows).allMatch(r -> r.issues().isEmpty());
        var distant = LedgerCheck.run(2026, "", List.of(full("2062-12-01", "", "", "", ""),
            full("12/2", "", "", "", ""))).rows();
        assertThat(distant.getLast().date()).isEqualTo(LocalDate.of(2026, 12, 2));
    }

    private Map<String, String> differences(Row precise, Row other) {
        return CrossCheck.compare(List.of(precise), List.of(other)).rows().getFirst().alternatives();
    }

    private Row full(String date, String item, String income, String expense, String balance) {
        return new Row(date, item, income, expense, balance, "", List.of(), false);
    }

    private Row row(String income, String expense, String balance) {
        return new Row("", "", income, expense, balance, "", List.of(), false);
    }
}
