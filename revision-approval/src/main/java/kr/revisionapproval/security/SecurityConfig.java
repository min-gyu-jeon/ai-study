package kr.revisionapproval.security;
import org.springframework.context.annotation.*;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.csrf.*;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.header.writers.ReferrerPolicyHeaderWriter.ReferrerPolicy;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
@Configuration
public class SecurityConfig {
    @Bean HttpSessionSecurityContextRepository contexts() {
        return new HttpSessionSecurityContextRepository();
    }
    @Bean SecurityFilterChain security(HttpSecurity http,
            HttpSessionSecurityContextRepository contexts) throws Exception {
        http.securityContext(c -> c.securityContextRepository(contexts))
        .csrf(c -> c.csrfTokenRepository(CookieCsrfTokenRepository.withHttpOnlyFalse())
        .csrfTokenRequestHandler(new CsrfTokenRequestAttributeHandler())
                .ignoringRequestMatchers("/api/public/approval",
                "/api/public/approval/decision"))
        .authorizeHttpRequests(a -> a.requestMatchers("/api/session",
                "/api/login",
                "/api/public/approval",
                "/api/public/approval/decision",
                "/",
                "/*.html",
                "/*.svg",
                "/*.txt",
                "/css/**",
                "/js/**",
                "/fonts/**").permitAll()
        .requestMatchers("/api/projects", "/api/projects/**", "/api/logout").authenticated().anyRequest().denyAll())
        .exceptionHandling(e -> e.authenticationEntryPoint((req,
                res,
                ex) -> error(res,
                401,
                "LOGIN_REQUIRED",
                "로그인이 필요합니다."))
        .accessDeniedHandler((req, res, ex) -> error(res, 403, "FORBIDDEN", "접근할 수 없습니다.")))
        .headers(h -> h.contentSecurityPolicy(c -> c.policyDirectives("default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"))
        .referrerPolicy(r -> r.policy(ReferrerPolicy.NO_REFERRER)))
        .requestCache(c -> c.disable()).logout(c -> c.disable());
        return http.build();
    }
    private void error(HttpServletResponse response, int status, String code, String message)throws IOException{
        response.setStatus(status);
        response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write("{\"code\":\""+code+"\",\"message\":\""+message+"\"}");
    }
}
