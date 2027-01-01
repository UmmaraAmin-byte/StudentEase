package com.studentease.examready;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class FileNamesTest {
    @Test
    public void readsTheNameFromTheServer() {
        assertEquals(
                "Lecture 1 – Übung+.pdf",
                FileNames.from("inline; filename*=UTF-8''Lecture%201%20%E2%80%93%20%C3%9Cbung+.pdf", "x"));
        assertEquals("x.pdf", FileNames.from("inline", "x.pdf"));
        assertEquals("x.pdf", FileNames.from(null, "x.pdf"));
        assertEquals("x.pdf", FileNames.from("inline; filename*=UTF-8''%ZZ", "x.pdf"));
    }

    @Test
    public void aNameIsNeverAPath() {
        assertEquals("_.._secret.pdf", FileNames.from("inline; filename*=UTF-8''..%2F..%2Fsecret.pdf", "x"));
        assertEquals("file", FileNames.safe(".."));
        assertEquals("file", FileNames.safe(""));
    }

    @Test
    public void aLongNameKeepsItsEnding() {
        String name = FileNames.safe("a".repeat(300) + ".docx");
        assertEquals(120, name.length());
        assertTrue(name.endsWith("a.docx"));
    }
}
