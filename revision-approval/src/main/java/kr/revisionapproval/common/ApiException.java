package kr.revisionapproval.common;
public class ApiException extends RuntimeException {
    private final int status;
    private final String code;
    public ApiException(int status, String code, String message) {
        super(message);
        this.status = status;
        this.code = code;
    }
    public int status() {
        return status;
    }
    public String code() {
        return code;
    }
    public static ApiException invalid() {
        return new ApiException(400, "INVALID", "입력값을 확인해 주세요.");
    }
    public static ApiException conflict() {
        return new ApiException(409, "CONFLICT", "현재 상태에서는 처리할 수 없습니다.");
    }
    public static ApiException missing() {
        return new ApiException(404, "NOT_FOUND", "요청한 정보를 찾을 수 없습니다.");
    }
    public static ApiException linkMissing() {
        return new ApiException(404, "LINK_NOT_FOUND", "승인 링크를 찾을 수 없습니다.");
    }
    public static String trim(String value, int min, int max) {
        if (value == null || value.indexOf(0)>=0) {
            throw invalid();
        }
        String result = value.strip();
        if (result.length()<min || result.length()>max) {
            throw invalid();
        }
        return result;
    }
}
