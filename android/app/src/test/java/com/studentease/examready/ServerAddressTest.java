package com.studentease.examready;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import com.studentease.examready.ServerAddress.Invalid;
import com.studentease.examready.ServerAddress.Problem;
import org.junit.Test;

public class ServerAddressTest {
    private static void gives(String typed, String address) throws Invalid {
        assertEquals(typed, address, ServerAddress.parse(typed));
    }

    private static void fails(String typed, Problem problem) {
        Invalid e = assertThrows(typed, Invalid.class, () -> ServerAddress.parse(typed));
        assertEquals(typed, problem, e.problem);
    }

    @Test
    public void aComputerOnTheSameNetwork() throws Invalid {
        gives("192.168.1.5", "http://192.168.1.5:8080");
        gives(" 192.168.1.5:8080 ", "http://192.168.1.5:8080");
        gives("http://192.168.1.5:8080/login", "http://192.168.1.5:8080");
        gives("10.0.2.2", "http://10.0.2.2:8080");
        gives("172.20.10.3:9000", "http://172.20.10.3:9000");
        gives("http://192.168.1.5", "http://192.168.1.5");
        gives("Laptop", "http://laptop:8080");
        gives("laptop.local", "http://laptop.local:8080");
    }

    @Test
    public void aServerOnTheInternetNeedsHttps() throws Invalid {
        gives("examready.example.com", "https://examready.example.com");
        gives("HTTPS://ExamReady.example.com:443/", "https://examready.example.com");
        gives("https://example.com:8443", "https://example.com:8443");
        fails("http://example.com", Problem.NEEDS_HTTPS);
        fails("http://8.8.8.8", Problem.NEEDS_HTTPS);
        fails("http://172.32.0.1", Problem.NEEDS_HTTPS);
        // A public name that only looks like a private address
        fails("http://192.168.1.5.example.com", Problem.NEEDS_HTTPS);
    }

    @Test
    public void streamlitPutsAPathInFront() throws Invalid {
        gives("readyexam.streamlit.app", "https://readyexam.streamlit.app");
        gives("https://readyexam.streamlit.app/~/+/app/login", "https://readyexam.streamlit.app");
        String online = "https://readyexam.streamlit.app";
        assertEquals(online + "/~/+/app/", ServerAddress.site(online));
        assertEquals(online + "/~/+/api/v1/health", ServerAddress.health(online));
        assertTrue(ServerAddress.sleeps(online));
        for (String own : new String[] {"http://192.168.1.5:8080", "https://streamlit.app.example.com"}) {
            assertEquals(own, ServerAddress.site(own));
            assertEquals(own + "/api/v1/health", ServerAddress.health(own));
            assertFalse(ServerAddress.sleeps(own));
        }
    }

    @Test
    public void onlyStreamlitWakesTheServer() {
        assertTrue(ServerAddress.wakes("https", "readyexam.streamlit.app"));
        assertTrue(ServerAddress.wakes("https", "share.streamlit.io"));
        assertFalse(ServerAddress.wakes("http", "share.streamlit.io"));
        assertFalse(ServerAddress.wakes("https", "evilstreamlit.io"));
        assertFalse(ServerAddress.wakes("https", "share.streamlit.io.example.com"));
        assertFalse(ServerAddress.wakes("mailto", null));
    }

    @Test
    public void typingMistakes() {
        for (String typed :
                new String[] {
                    "", "  ", "192.168.1", "192.168.1.300", "192.168.1.5:99999", "192.168.1.5:0",
                    "my laptop", "ftp://192.168.1.5", "javascript:alert(1)", "file:///etc/hosts",
                    "http://", "http://user:pass@192.168.1.5", "http://good@bad.example.com"
                }) {
            fails(typed, Problem.NOT_AN_ADDRESS);
        }
    }

    @Test
    public void onlyTheServerOpensInsideTheApp() {
        String server = "http://192.168.1.5:8080";
        assertTrue(ServerAddress.sameServer(server, server));
        assertTrue(ServerAddress.sameServer(server, server + "/login"));
        assertFalse(ServerAddress.sameServer(server, "http://192.168.1.5:80801/"));
        assertFalse(ServerAddress.sameServer(server, "http://192.168.1.5:8080@evil.example/"));
        assertFalse(ServerAddress.sameServer(server, "https://example.com/?" + server + "/"));
        assertFalse(ServerAddress.sameServer(null, "about:blank"));
        // The app starts without a page to go back to.
        assertFalse(ServerAddress.sameServer(server, null));
    }
}
