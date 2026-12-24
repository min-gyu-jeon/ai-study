package kr.ledgerreader.quick;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import kr.ledgerreader.check.LedgerCheck;
import kr.ledgerreader.ledger.Row;
import org.junit.jupiter.api.Test;

/** 모델 파일을 받아 둔 컴퓨터에서만 돈다(scripts/get-models.sh). */
class WordReaderTest {
    @Test
    void readsAmountsOfSampleLedger() throws Exception {
        var models = Path.of("models");
        assumeTrue(WordReader.installed(models));
        List<Row> rows;
        try (var reader = new WordReader(models)) {
            rows = TableLayout.rows(reader.read(ImageIO.read(getClass().getResource("/sample/ledger.jpg"))));
        }
        assertThat(rows).allSatisfy(row -> assertThat(row.doubts()).isSubsetOf("date"));
        assertThat(rows).hasSize(12);
        assertThat(rows.get(8).expense()).isEqualTo("91,450");
        assertThat(LedgerCheck.run(2026, "", rows).summary().verified()).isEqualTo(11);
    }
}
