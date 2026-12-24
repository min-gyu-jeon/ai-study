package kr.revisionapproval;
import kr.revisionapproval.project.ProjectService;
import kr.revisionapproval.approval.ApprovalService;
import kr.revisionapproval.common.ApiException;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.security.test.context.support.WithMockUser;
import java.time.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicReference;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import jakarta.servlet.http.Cookie;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
class ApiTest extends ContractSupport {
    /** 브라우저처럼 쿠키와 헤더를 함께 보낸다. 시큐리티의 csrf()는 공유 컨텍스트의 토큰 저장소를 바꿔 다른 테스트를 깨뜨린다. */
    private static RequestPostProcessor csrfCookie() {
        return request -> {
            request.setCookies(new Cookie("XSRF-TOKEN", "test-token"));
            request.addHeader("X-XSRF-TOKEN", "test-token");
            return request;
        };
    }

    @Test void onlyStaticFilesAndSessionArePublic() throws Exception {
        mvc.perform(get("/api/projects")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/session")).andExpect(cookie().exists("XSRF-TOKEN"));
        mvc.perform(get("/test-public.txt")).andExpect(status().isOk());
    }
    @Test @WithMockUser void postWithoutCsrfTokenIsForbidden() throws Exception {
        mvc.perform(post("/api/projects")).andExpect(status().isForbidden());
    }
    @Test void loginOpensApiAndUnknownFieldIsRejected() throws Exception {
        var sessionResult = mvc.perform(get("/api/session")).andReturn();
        var cookie = sessionResult.getResponse().getCookie("XSRF-TOKEN");
        var login = mvc.perform(post("/api/login").cookie(cookie).header("X-XSRF-TOKEN", cookie.getValue())
        .contentType("application/json").content("{\"password\":\"test-password\"}"))
        .andExpect(status().isNoContent()).andReturn();
        var session = (org.springframework.mock.web.MockHttpSession)login.getRequest().getSession(false);
        mvc.perform(get("/api/projects").session(session)).andExpect(status().isOk());
        mvc.perform(post("/api/projects").session(session).cookie(cookie).header("X-XSRF-TOKEN", cookie.getValue())
        .contentType("application/json").content("{\"unknown\":true}"))
        .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("INVALID"));
    }
    @Test @WithMockUser void unsupportedMethodAndMediaTypeKeepStatus() throws Exception {
        mvc.perform(put("/api/projects").with(csrfCookie()))
        .andExpect(status().isMethodNotAllowed());
        mvc.perform(post("/api/projects").with(csrfCookie())
        .contentType("text/plain").content("test")).andExpect(status().isUnsupportedMediaType());
    }
    @Test @WithMockUser void nulInDescriptionReturnsBadRequest() throws Exception {
        long id = project(1);
        mvc.perform(post("/api/projects/" + id + "/revisions")
        .with(csrfCookie())
        .contentType("application/json").content("{\"description\":\"bad\\u0000text\",\"excluded\":false}"))
        .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("INVALID"));
    }
}
