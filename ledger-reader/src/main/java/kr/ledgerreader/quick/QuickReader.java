package kr.ledgerreader.quick;

import jakarta.annotation.PreDestroy;
import java.io.ByteArrayInputStream;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import kr.ledgerreader.ledger.Row;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** 작은 손글씨 모델로 몇 초 만에 초안을 만든다. 없어도 되는 기능이라, 실패하면 빈 목록을 돌려준다. */
@Component
public class QuickReader {
    private static final Logger log = LoggerFactory.getLogger(QuickReader.class);
    private final Path directory;
    private WordReader words;

    public QuickReader(@Value("${ledger.models-dir}") Path directory) {
        this.directory = directory;
    }

    public boolean ready() {
        return WordReader.installed(directory);
    }

    public synchronized List<Row> read(byte[] photo) {
        if (!ready()) {
            return List.of();
        }
        try {
            if (words == null) {
                words = new WordReader(directory);
            }
            return TableLayout.rows(words.read(ImageIO.read(new ByteArrayInputStream(photo))));
        } catch (Exception | LinkageError ex) {
            // 예외 문구에는 사진 내용이 들어갈 수 있어 종류만 남긴다.
            log.warn("Quick reader failed: {}", ex.getClass().getName());
            return List.of();
        }
    }

    @PreDestroy
    synchronized void close() throws Exception {
        if (words != null) {
            words.close();
        }
    }
}
