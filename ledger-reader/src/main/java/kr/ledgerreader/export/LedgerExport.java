package kr.ledgerreader.export;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.List;
import kr.ledgerreader.check.LedgerCheck;
import kr.ledgerreader.ledger.Row;
import org.apache.poi.ss.usermodel.CellStyle;
import org.apache.poi.ss.usermodel.FillPatternType;
import org.apache.poi.ss.usermodel.IndexedColors;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.springframework.stereotype.Component;

@Component
public class LedgerExport {
    public byte[] write(LedgerCheck.Result check) throws IOException {
        return write(check, null);
    }

    public byte[] write(LedgerCheck.Result check, String notice) throws IOException {
        try (var book = new XSSFWorkbook(); var output = new ByteArrayOutputStream()) {
            var sheet = book.createSheet("장부");
            sheet.createFreezePane(0, 1);
            var header = sheet.createRow(0);
            var labels = List.of("날짜", "항목", "수입", "지출", "잔액", "메모", "확인");
            int[] widths = {14, 27, 16, 16, 16, 30, 55};
            for (int i = 0; i < labels.size(); i++) {
                header.createCell(i).setCellValue(labels.get(i));
                sheet.setColumnWidth(i, widths[i] * 256);
            }
            var dateStyle = style(book, "yyyy-mm-dd", false);
            var moneyStyle = style(book, "#,##0", false);
            var yellow = style(book, null, true);
            var yellowDate = style(book, "yyyy-mm-dd", true);
            var yellowMoney = style(book, "#,##0", true);
            var wrapped = style(book, null, false);
            wrapped.setWrapText(true);
            int index = 1;
            for (var checked : check.rows()) {
                var row = sheet.createRow(index++);
                var source = checked.source();
                var date = row.createCell(0);
                if (checked.date() != null) {
                    date.setCellValue(checked.date());
                }
                date.setCellStyle(dateStyle);
                row.createCell(1).setCellValue(source.item());
                Long[] amounts = {checked.income(), checked.expense(), checked.balance()};
                for (int col = 0; col < amounts.length; col++) {
                    var cell = row.createCell(col + 2);
                    if (amounts[col] != null) {
                        cell.setCellValue(amounts[col]);
                    }
                    cell.setCellStyle(moneyStyle);
                }
                row.createCell(5).setCellValue(source.memo());
                var messages = new java.util.ArrayList<String>();
                for (var issue : checked.issues()) {
                    int col = Row.FIELDS.indexOf(issue.field());
                    var highlight = col == 0 ? yellowDate : col >= 2 && col <= 4 ? yellowMoney : yellow;
                    row.getCell(col).setCellStyle(highlight);
                    messages.add(issue.message());
                }
                if (source.checked()) {
                    messages.add("직접 확인");
                } else if (checked.verified()) {
                    messages.add("검산 맞음");
                } else if (checked.unverified()) {
                    messages.add("검산 못 함");
                }
                var note = row.createCell(6);
                note.setCellValue(String.join("\n", messages));
                note.setCellStyle(wrapped);
            }
            var total = sheet.createRow(index);
            total.createCell(1).setCellValue("합계");
            for (int col = 2; col <= 3; col++) {
                char letter = (char) ('A' + col);
                var cell = total.createCell(col);
                cell.setCellFormula("SUM(%c2:%c%d)".formatted(letter, letter, index));
                cell.setCellStyle(moneyStyle);
            }
            if (notice != null) {
                var note = total.createCell(6);
                note.setCellValue(notice);
                note.setCellStyle(wrapped);
            }
            book.write(output);
            return output.toByteArray();
        }
    }

    private CellStyle style(XSSFWorkbook book, String format, boolean highlight) {
        var style = book.createCellStyle();
        if (format != null) {
            style.setDataFormat(book.createDataFormat().getFormat(format));
        }
        if (highlight) {
            style.setFillForegroundColor(IndexedColors.YELLOW.getIndex());
            style.setFillPattern(FillPatternType.SOLID_FOREGROUND);
        }
        return style;
    }
}
