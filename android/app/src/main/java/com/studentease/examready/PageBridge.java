package com.studentease.examready;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;

/**
 * Does two things that a page in a WebView cannot: print, and save a file that the page made.
 * Only pages from the chosen server are ever loaded next to it.
 */
final class PageBridge {
    interface Listener {
        void onPrint();

        /** Called with null when the file could not be written. */
        void onFile(File file, String name);
    }

    static final String NAME = "ExamReadyApp";

    /** Runs in each page. Hands a file over in pieces, because one long text would fill the memory. */
    static final String SCRIPT =
            "(() => {"
                    + "if (window.examReadyAppReady) return; window.examReadyAppReady = true;"
                    + "const app = window." + NAME + ", blobs = new Map();"
                    + "const create = URL.createObjectURL, revoke = URL.revokeObjectURL;"
                    + "const click = HTMLAnchorElement.prototype.click;"
                    + "URL.createObjectURL = (b) => { const u = create.call(URL, b); blobs.set(u, b); return u; };"
                    + "URL.revokeObjectURL = (u) => { blobs.delete(u); revoke.call(URL, u); };"
                    + "const text = (part) => new Promise((done, fail) => {"
                    + "  const r = new FileReader(); r.onerror = fail;"
                    + "  r.onload = () => done(r.result.slice(r.result.indexOf(',') + 1)); r.readAsDataURL(part); });"
                    + "const save = async (blob, name) => {"
                    + "  const size = 768 * 1024; app.fileStart();"
                    + "  for (let i = 0; i < blob.size; i += size) app.filePart(await text(blob.slice(i, i + size)));"
                    + "  app.fileEnd(name); };"
                    + "HTMLAnchorElement.prototype.click = function () {"
                    + "  const blob = this.download && blobs.get(this.href);"
                    + "  if (blob) save(blob, this.download); else click.call(this); };"
                    + "window.print = () => app.print();"
                    + "})()";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final File file;
    private final Listener listener;
    private OutputStream out;
    private boolean failed;

    PageBridge(Context context, Listener listener) {
        this.file = new File(context.getCacheDir(), "to-save");
        this.listener = listener;
    }

    @JavascriptInterface
    public void print() {
        main.post(listener::onPrint);
    }

    @JavascriptInterface
    public synchronized void fileStart() {
        close();
        failed = false;
        try {
            out = new FileOutputStream(file);
        } catch (IOException e) {
            failed = true;
        }
    }

    @JavascriptInterface
    public synchronized void filePart(String base64) {
        if (failed || out == null) {
            return;
        }
        try {
            out.write(Base64.decode(base64, Base64.DEFAULT));
        } catch (IOException | IllegalArgumentException e) {
            failed = true;
        }
    }

    @JavascriptInterface
    public synchronized void fileEnd(String name) {
        boolean good = out != null && !failed;
        good &= close();
        File result = good ? file : null;
        main.post(() -> listener.onFile(result, FileNames.safe(name == null ? "" : name)));
    }

    private boolean close() {
        try {
            if (out != null) {
                out.close();
            }
            return true;
        } catch (IOException e) {
            return false;
        } finally {
            out = null;
        }
    }
}
