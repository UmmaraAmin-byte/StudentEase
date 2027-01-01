package com.studentease.examready;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** Asks the server who it is before the app shows a sign-in page from it. */
final class ServerCheck {
    enum Result { OK, UNREACHABLE, NOT_EXAMREADY, DOWN }

    private static final int TIMEOUT_MS = 8000;
    private static final int MOST_BYTES = 4096;

    private ServerCheck() {}

    static Result run(String server) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(ServerAddress.health(server)).openConnection();
            connection.setConnectTimeout(TIMEOUT_MS);
            connection.setReadTimeout(TIMEOUT_MS);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(false);
            int status = connection.getResponseCode();
            return judge(status, status == 200 ? read(connection.getInputStream()) : "");
        } catch (IOException e) {
            return Result.UNREACHABLE;
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    static Result judge(int status, String body) {
        if (status >= 500) {
            return Result.DOWN;
        }
        if (status != 200 || !body.contains("\"status\"") || !body.contains("\"worker\"")) {
            return body.contains("\"redis\"") ? Result.DOWN : Result.NOT_EXAMREADY;
        }
        return Result.OK;
    }

    private static String read(InputStream in) throws IOException {
        try (in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[1024];
            int count;
            while (out.size() < MOST_BYTES && (count = in.read(buffer)) != -1) {
                out.write(buffer, 0, count);
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
