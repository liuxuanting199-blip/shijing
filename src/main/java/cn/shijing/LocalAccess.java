package cn.shijing;

import jakarta.servlet.*;
import jakarta.servlet.http.*;
import java.io.IOException;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

@Component
public class LocalAccess extends OncePerRequestFilter {
    @Override
    protected void doFilterInternal(HttpServletRequest r,HttpServletResponse s,FilterChain chain)
            throws IOException, ServletException {
        s.setHeader("X-Content-Type-Options","nosniff");
        s.setHeader("X-Frame-Options","DENY");
        s.setHeader("Referrer-Policy","no-referrer");
        s.setHeader("Content-Security-Policy","default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'");
        String host=r.getServerName();
        if(!("127.0.0.1".equals(host)||"localhost".equals(host))
            || "cross-site".equals(r.getHeader("Sec-Fetch-Site"))
            || ("POST".equals(r.getMethod())&&!"studio".equals(r.getHeader("X-Shijing")))){
            s.sendError(403);
            return;
        }
        chain.doFilter(r,s);
    }
}
