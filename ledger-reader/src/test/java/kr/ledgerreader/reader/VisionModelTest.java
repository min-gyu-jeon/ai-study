package kr.ledgerreader.reader;

import java.time.Duration;
import java.util.List;
import kr.ledgerreader.ledger.Row;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class VisionModelTest {
    private final VisionModel model = new VisionModel(new ObjectMapper(), "", "", Duration.ZERO, Duration.ZERO);
    private final String blank = """
        {"c":[" ","","","","",""],"d":[1]}""";

    @Test
    void discardsBlankRowsButKeepsMemo() {
        String memo = """
            {"c":["","","","","","메모"],"d":[]}""";
        List<Row> rows = model.decode("{\"rows\":[" + blank + "," + memo + "]}");
        assertThat(rows).extracting(Row::memo).containsExactly("메모");
    }

    @Test
    void blankOnlyFailsLikeEmptyResult() {
        assertThatThrownBy(() -> model.decode("{\"rows\":[" + blank + "]}"))
            .isInstanceOf(VisionModel.ReadFailure.class).hasMessageContaining("줄을 찾지 못했습니다");
    }
}
