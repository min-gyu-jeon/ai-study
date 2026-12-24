package kr.ledgerreader.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.ErrorResponse;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

@RestControllerAdvice
public class Errors {
    private static final Logger log = LoggerFactory.getLogger(Errors.class);

    public record Error(String code, String message) {
    }

    @ExceptionHandler(ApiException.class)
    ResponseEntity<Error> api(ApiException e) {
        return ResponseEntity.status(e.status()).body(new Error(e.code(), e.getMessage()));
    }

    @ExceptionHandler({
        HttpMessageNotReadableException.class, MethodArgumentTypeMismatchException.class,
        org.springframework.web.bind.ServletRequestBindingException.class})
    ResponseEntity<Error> invalid(Exception e) {
        return api(ApiException.invalid("요청 형식이 잘못되었습니다."));
    }

    @ExceptionHandler(org.springframework.web.multipart.MaxUploadSizeExceededException.class)
    ResponseEntity<Error> uploadLimit() {
        return api(new ApiException(413, "TOO_LARGE", "사진은 12MB 이하여야 합니다."));
    }

    @ExceptionHandler(NoResourceFoundException.class)
    ResponseEntity<Error> missing(Exception e) {
        return api(ApiException.missing());
    }

    @ExceptionHandler(Exception.class)
    ResponseEntity<Error> unexpected(Exception e) {
        if (e instanceof ErrorResponse response) {
            return ResponseEntity.status(response.getStatusCode()).headers(response.getHeaders())
                .body(new Error("INVALID", "요청을 처리할 수 없습니다."));
        }
        // Exception messages and causes may contain submitted values.
        var safe = new RuntimeException(e.getClass().getName());
        safe.setStackTrace(e.getStackTrace());
        log.error("Unexpected server error", safe);
        return ResponseEntity.internalServerError().body(new Error("INTERNAL", "서버 오류가 발생했습니다."));
    }
}
