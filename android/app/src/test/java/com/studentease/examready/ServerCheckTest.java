package com.studentease.examready;

import static org.junit.Assert.assertEquals;

import com.studentease.examready.ServerCheck.Result;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import org.junit.Test;

public class ServerCheckTest {
    /** What the check says about a server that gives this answer. */
    private static Result answer(String status, String body) throws Exception {
        try (ServerSocket socket = new ServerSocket(0, 1, InetAddress.getLoopbackAddress())) {
            Thread server =
                    new Thread(
                            () -> {
                                try (Socket client = socket.accept();
                                        OutputStream out = client.getOutputStream()) {
                                    client.getInputStream().read(new byte[2048]);
                                    String head = "HTTP/1.1 " + status + "\r\nContent-Length: "
                                            + body.length() + "\r\nConnection: close\r\n\r\n";
                                    out.write((head + body).getBytes(StandardCharsets.UTF_8));
                                } catch (IOException ignored) {
                                    // The check then reports that nothing answers.
                                }
                            });
            server.start();
            Result result = ServerCheck.run("http://127.0.0.1:" + socket.getLocalPort());
            server.join();
            return result;
        }
    }

    @Test
    public void knowsExamReady() throws Exception {
        assertEquals(Result.OK, answer("200 OK", "{\"status\":\"ok\",\"worker\":\"ok\"}"));
        assertEquals(Result.OK, answer("200 OK", "{\"status\":\"ok\",\"worker\":\"down\"}"));
    }

    @Test
    public void saysWhenItIsDown() throws Exception {
        assertEquals(Result.DOWN, answer("502 Bad Gateway", "<html>"));
        assertEquals(Result.DOWN, answer("200 OK", "{\"status\":\"down\",\"redis\":\"down\"}"));
    }

    @Test
    public void refusesAnythingElse() throws Exception {
        assertEquals(Result.NOT_EXAMREADY, answer("200 OK", "<html>router</html>"));
        assertEquals(Result.NOT_EXAMREADY, answer("404 Not Found", ""));
        assertEquals(Result.NOT_EXAMREADY, answer("302 Found", ""));
    }

    @Test
    public void noticesThatNothingAnswers() throws Exception {
        int free;
        try (ServerSocket socket = new ServerSocket(0)) {
            free = socket.getLocalPort();
        }
        assertEquals(Result.UNREACHABLE, ServerCheck.run("http://127.0.0.1:" + free));
    }
}
