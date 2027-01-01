package com.studentease.examready;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.regex.Pattern;

/** Turns what a person types into the address of the server. */
final class ServerAddress {
    enum Problem { NOT_AN_ADDRESS, NEEDS_HTTPS }

    static final class Invalid extends Exception {
        final Problem problem;

        Invalid(Problem problem) {
            super(problem.name());
            this.problem = problem;
        }
    }

    /** The port that docker-compose.yml opens. */
    private static final int LOCAL_PORT = 8080;
    private static final String BYTE = "(25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)";
    private static final Pattern IPV4 = Pattern.compile(BYTE + "(\\." + BYTE + "){3}");
    private static final Pattern PRIVATE =
            Pattern.compile("(10|127|192\\.168|169\\.254|172\\.(1[6-9]|2\\d|3[01]))\\..*");
    private static final Pattern NAME =
            Pattern.compile("[a-z\\d]([a-z\\d-]*[a-z\\d])?(\\.[a-z\\d]([a-z\\d-]*[a-z\\d])?)*");

    private ServerAddress() {}

    /** Gives "scheme://host" or "scheme://host:port", without a path. */
    static String parse(String typed) throws Invalid {
        String text = typed.trim();
        boolean hasScheme = text.contains("://");
        URI uri;
        try {
            uri = new URI(hasScheme ? text : "http://" + text);
        } catch (URISyntaxException e) {
            throw new Invalid(Problem.NOT_AN_ADDRESS);
        }
        String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
        // "192.168.1" and "192.168.1.300" are typing mistakes, not names.
        boolean numeric = host.matches("[\\d.]*");
        if (uri.getUserInfo() != null
                || uri.getPort() > 65535
                || uri.getPort() == 0
                || !(numeric ? IPV4 : NAME).matcher(host).matches()) {
            throw new Invalid(Problem.NOT_AN_ADDRESS);
        }
        boolean local = isLocal(host);
        String scheme = uri.getScheme().toLowerCase(Locale.ROOT);
        if (!hasScheme) {
            scheme = local ? "http" : "https";
        } else if (!scheme.equals("http") && !scheme.equals("https")) {
            throw new Invalid(Problem.NOT_AN_ADDRESS);
        }
        if (scheme.equals("http") && !local) {
            throw new Invalid(Problem.NEEDS_HTTPS);
        }
        int port = uri.getPort();
        if (port == -1 && !hasScheme && local) {
            port = LOCAL_PORT;
        }
        boolean usual = port == -1 || port == (scheme.equals("http") ? 80 : 443);
        return scheme + "://" + host + (usual ? "" : ":" + port);
    }

    /** True for an address that only the same network can reach. */
    private static boolean isLocal(String host) {
        if (IPV4.matcher(host).matches()) {
            return PRIVATE.matcher(host).matches();
        }
        return !host.contains(".") || host.endsWith(".local");
    }

    /** Whether a link stays inside the app. Everything else opens in the browser. */
    static boolean sameServer(String server, String url) {
        return server != null
                && url != null
                && (url.equals(server)
                        || url.startsWith(server + "/")
                        || url.startsWith(server + "?")
                        || url.startsWith(server + "#"));
    }
}
