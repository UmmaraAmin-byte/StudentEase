package com.studentease.examready;

import java.io.UnsupportedEncodingException;
import java.net.URLDecoder;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The name of a downloaded file. Android's own guess ignores the form that our server sends. */
final class FileNames {
    private static final Pattern EXTENDED =
            Pattern.compile("filename\\*=UTF-8''([^;\\s]+)", Pattern.CASE_INSENSITIVE);
    private static final int LONGEST = 120;

    private FileNames() {}

    static String from(String disposition, String fallback) {
        Matcher match = EXTENDED.matcher(disposition == null ? "" : disposition);
        if (!match.find()) {
            return safe(fallback);
        }
        try {
            // A plus sign stays a plus sign in this header.
            return safe(URLDecoder.decode(match.group(1).replace("+", "%2B"), "UTF-8"));
        } catch (UnsupportedEncodingException | IllegalArgumentException e) {
            return safe(fallback);
        }
    }

    /** One plain file name, never a path. */
    static String safe(String name) {
        String clean = name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "_").replaceAll("^[.\\s]+", "").trim();
        if (clean.length() > LONGEST) {
            int dot = clean.lastIndexOf('.');
            String end = dot > 0 && clean.length() - dot <= 10 ? clean.substring(dot) : "";
            clean = clean.substring(0, LONGEST - end.length()) + end;
        }
        return clean.isEmpty() ? "file" : clean;
    }
}
