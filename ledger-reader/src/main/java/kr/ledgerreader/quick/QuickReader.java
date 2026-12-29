package kr.ledgerreader.quick;

import jakarta.annotation.PreDestroy;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import kr.ledgerreader.ledger.Row;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/** 작은 손글씨 모델로 몇 초 만에 초안을 만든다. 없어도 되는 기능이라, 실패하면 빈 목록을 돌려준다. */
@Component
public class QuickReader {
    private static final Logger log = LoggerFactory.getLogger(QuickReader.class);
    private final Path directory;
    private WordReader words;
    private volatile boolean failed;

    public QuickReader(@Value("${ledger.models-dir}") Path directory) {
        this.directory = directory;
    }

    public boolean ready() {
        return !failed && WordReader.installed(directory);
    }

    /** 첫 장부터 빨리 읽도록, 켤 때 모델을 GPU에 올리고 빈 그림을 한 번 읽어 둔다. */
    @EventListener(ApplicationReadyEvent.class)
    void prepare() {
        Thread.ofPlatform().daemon().name("quick-reader").start(() -> {
            synchronized (this) {
                if (WordReader.installed(directory)) {
                    words(new BufferedImage(1600, 1200, BufferedImage.TYPE_INT_RGB));
                }
            }
        });
    }

    /** 실패해도 다음 사진에서 다시 해 본다. GPU 메모리가 잠깐 모자랐을 수 있다. */
    public synchronized List<Row> read(byte[] photo) {
        if (!WordReader.installed(directory)) {
            return List.of();
        }
        try {
            return TableLayout.rows(words(ImageIO.read(new ByteArrayInputStream(photo))));
        } catch (Exception ex) {
            // 예외 문구에는 사진 내용이 들어갈 수 있어 종류만 남긴다.
            log.warn("Quick reader failed: {}", ex.getClass().getName());
            return List.of();
        }
    }

    /** GPU로 글자를 읽는다. 읽지 못하면 빈 목록을 돌려주고, 쓸 수 없는 상태로 표시한다. */
    private List<Word> words(BufferedImage photo) {
        try {
            if (words == null) {
                words = new WordReader(directory);
                log.info("Quick reader is running on the GPU");
            }
            var found = words.read(photo);
            failed = false;
            return found;
        } catch (Exception | LinkageError ex) {
            failed = true;
            // GPU 오류 문구에는 장치와 메모리 상태만 있고 사진 내용은 없다.
            log.warn("Quick reader could not use the GPU: {}", ex.getMessage());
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
