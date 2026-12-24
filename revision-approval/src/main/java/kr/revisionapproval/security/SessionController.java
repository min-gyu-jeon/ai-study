package kr.revisionapproval.security;
import jakarta.servlet.http.*;
import org.springframework.core.env.ConfigurableEnvironment;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.HttpStatus;
import kr.revisionapproval.common.ApiException;
import java.security.Principal;
import java.util.List;
@RestController @RequestMapping("/api")
public class SessionController {
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();
    private final String passwordHash;
    private final HttpSessionSecurityContextRepository contexts;
    public SessionController(ConfigurableEnvironment environment, HttpSessionSecurityContextRepository contexts) {
        String password = environment.getProperty("app.maker-password", "");
        if (password.isBlank()) {
            throw new IllegalStateException("MAKER_PASSWORD 환경 변수를 설정해 주세요.");
        }
        passwordHash = encoder.encode(password);
        this.contexts = contexts;
    }
    public record Session(boolean authenticated) {
    }
    public record Login(String password) {
    }
    @GetMapping("/session") Session session(Principal principal, CsrfToken token) {
        token.getToken();
        return new Session(principal != null);
    }
    @PostMapping("/login") @ResponseStatus(HttpStatus.NO_CONTENT)
    void login(@RequestBody Login body, HttpServletRequest request, HttpServletResponse response) {
        if (body.password == null || !encoder.matches(body.password, passwordHash)) {
            throw new ApiException(401, "BAD_PASSWORD", "비밀번호가 올바르지 않습니다.");
        }
        request.getSession();
        request.changeSessionId();
        var context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(UsernamePasswordAuthenticationToken.authenticated("maker",
                null,
                List.of(new SimpleGrantedAuthority("ROLE_MAKER"))));
        SecurityContextHolder.setContext(context);
        contexts.saveContext(context, request, response);
    }
    @PostMapping("/logout") @ResponseStatus(HttpStatus.NO_CONTENT)
    void logout(HttpServletRequest request, HttpServletResponse response) {
        var session = request.getSession(false);
        if (session != null) {
            session.invalidate();
        }
        SecurityContextHolder.clearContext();
        contexts.saveContext(SecurityContextHolder.createEmptyContext(), request, response);
    }
}
