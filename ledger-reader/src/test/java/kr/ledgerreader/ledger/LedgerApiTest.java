package kr.ledgerreader.ledger;

import java.io.ByteArrayInputStream;
import java.util.List;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import kr.ledgerreader.quick.QuickReader;
import kr.ledgerreader.reader.ReadQueue;
import kr.ledgerreader.reader.VisionModel;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import tools.jackson.databind.ObjectMapper;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = "spring.datasource.url=jdbc:h2:mem:api-test;DB_CLOSE_DELAY=-1")
@AutoConfigureMockMvc
class LedgerApiTest {
    @Autowired private LedgerService service;
    @Autowired private MockMvc mvc;
    @Autowired private ObjectMapper json;
    @MockitoBean private QuickReader quick;
    @MockitoBean private VisionModel vision;
    @MockitoBean private ReadQueue queue;

    @Test
    void rereadSwapsEditedRowsTwiceAndRejectsStaleRestore() throws Exception {
        String path = create();
        mvc.perform(get(path)).andExpect(jsonPath("$.restorable").value(false));
        restore(path, 0).andExpect(status().isConflict());
        save(path, 0, true);
        when(vision.read(any(), any(), any())).thenReturn(List.of(row("새 줄", false)));
        reread(path);
        mvc.perform(get(path)).andExpect(jsonPath("$.restorable").value(true));
        long version = version(path);
        restore(path, version - 1).andExpect(status().isConflict());
        restore(path, version).andExpect(status().isOk())
            .andExpect(jsonPath("$.rows[0].item").value("수정"))
            .andExpect(jsonPath("$.rows[0].checked").value(true));
        restore(path, version(path)).andExpect(status().isOk())
            .andExpect(jsonPath("$.rows[0].item").value("새 줄"));
    }

    @Test
    void exportRequiresCurrentVersion() throws Exception {
        String path = create() + "/export";
        mvc.perform(get(path)).andExpect(status().isBadRequest());
        mvc.perform(get(path).param("version", "1")).andExpect(status().isConflict());
        mvc.perform(get(path).param("version", "0")).andExpect(status().isOk());
    }

    @Test
    void noticeSurvivesSaveAndAppearsInExcelUntilDismissed() throws Exception {
        String path = create();
        var failure = org.mockito.Mockito.mock(VisionModel.ReadFailure.class);
        when(failure.getMessage()).thenReturn("줄을 찾지 못했습니다");
        when(vision.read(any(), any(), any())).thenThrow(failure);
        reread(path);
        var before = json.readTree(mvc.perform(get(path)).andReturn().getResponse().getContentAsByteArray());
        String notice = before.get("error").asString();
        assertThat(notice).contains("줄을 찾지 못했습니다");
        assertThat(before.get("rows").get(0).get("item").asString()).isEqualTo("원본");
        assertThat(before.get("restorable").asBoolean()).isFalse();
        save(path, version(path), false);
        mvc.perform(get(path)).andExpect(jsonPath("$.error").value(notice));
        var bytes = mvc.perform(get(path + "/export").param("version", Long.toString(version(path))))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
        try (var workbook = new XSSFWorkbook(new ByteArrayInputStream(bytes))) {
            assertThat(workbook.getSheet("장부").getRow(2).getCell(6)
                .getStringCellValue()).isEqualTo(notice);
        }
        long current = version(path);
        mvc.perform(delete(path + "/notice").param("version", Long.toString(current - 1)).header("X-Ledger", "1"))
            .andExpect(status().isConflict());
        mvc.perform(get(path)).andExpect(jsonPath("$.error").value(notice));
        mvc.perform(delete(path + "/notice").param("version", Long.toString(current)).header("X-Ledger", "1"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.error").doesNotExist());
    }

    @Test
    void checkingUnverifiedRowClearsFlag() throws Exception {
        String path = create();
        mvc.perform(get(path)).andExpect(jsonPath("$.rows[0].unverified").value(true));
        save(path, 0, true);
        mvc.perform(get(path)).andExpect(jsonPath("$.rows[0].unverified").value(false))
            .andExpect(jsonPath("$.summary.unverified").value(0));
    }

    private Row row(String item, boolean checked) {
        return new Row("1/2", item, "10", "", "", "", List.of(), checked);
    }

    private String create() {
        var input = new LedgerInput("장부", 2024, "", List.of(row("원본", false)));
        return "/api/ledgers/" + service.create(input, new Photo(new byte[]{1}, "image/png"), false).id();
    }

    private void save(String path, long version, boolean checked) throws Exception {
        var edit = new LedgerController.Update(version, "장부", 2024, "", List.of(row("수정", checked)));
        mvc.perform(put(path).header("X-Ledger", "1").contentType("application/json")
            .content(json.writeValueAsBytes(edit))).andExpect(status().isOk());
    }

    private long version(String path) throws Exception {
        return json.readTree(mvc.perform(get(path)).andReturn().getResponse().getContentAsByteArray())
            .get("version").asLong();
    }

    private void reread(String path) throws Exception {
        doAnswer(call -> {
            Consumer<BooleanSupplier> work = call.getArgument(1);
            work.accept(() -> false);
            return null;
        }).when(queue).submit(anyLong(), any());
        mvc.perform(post(path + "/read").header("X-Ledger", "1")).andExpect(status().isAccepted());
    }

    private org.springframework.test.web.servlet.ResultActions restore(String path, long version) throws Exception {
        return mvc.perform(post(path + "/restore").header("X-Ledger", "1").contentType("application/json")
            .content("{\"version\":" + version + "}"));
    }
}
