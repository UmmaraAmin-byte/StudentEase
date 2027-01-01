package com.studentease.examready;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.graphics.Bitmap;
import android.graphics.Insets;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Message;
import android.os.SystemClock;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Shows the web app from its server. Asks for the address of the server if it knows none. */
public final class MainActivity extends Activity implements PageBridge.Listener {
    private static final String CHANGE_SERVER = "com.studentease.examready.CHANGE_SERVER";
    /** Not "server", which version 1.0 used for a computer on the same Wi-Fi. */
    private static final String SERVER = "address";
    private static final String PAGE = "page";
    private static final int PICK_FILES = 1;
    private static final int SAVE_FILE = 2;
    private static final int SAVE_SIGN_IN_MS = 3000;
    private static final int WAKING_CHECK_MS = 5000;
    private static final long LONG_AWAY_MS = 60 * 60 * 1000;
    /** The oldest browser engine that the web app's styles work in. */
    private static final int OLDEST_WEBVIEW = 111;
    private static final Pattern ENGINE = Pattern.compile("Chrome/(\\d{1,6})");

    private final ExecutorService background = Executors.newSingleThreadExecutor();
    private SharedPreferences saved;
    private FileOpener opener;
    private View connectScreen;
    private View form;
    private LinearLayout webScreen;
    private View wakeHint;
    private ViewGroup popupScreen;
    private ViewGroup popupHolder;
    private EditText address;
    private TextView message;
    private Button go;
    private WebView web;
    private WebView popup;
    private String server;
    /** While true, the page is the one that wakes the server, not ExamReady. */
    private boolean waking;
    /** Counts the tries to connect, so that the answer to an older one changes nothing. */
    private int attempt;
    private long leftAt;
    private File fileToSave;
    private ValueCallback<Uri[]> picking;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.main);
        connectScreen = findViewById(R.id.connect);
        form = findViewById(R.id.form);
        webScreen = findViewById(R.id.web);
        wakeHint = findViewById(R.id.wake_hint);
        popupScreen = findViewById(R.id.popup);
        popupHolder = findViewById(R.id.popup_web);
        address = findViewById(R.id.address);
        message = findViewById(R.id.message);
        go = findViewById(R.id.go);
        findViewById(R.id.root).setOnApplyWindowInsetsListener(MainActivity::keepClearOfBars);
        findViewById(R.id.close).setOnClickListener(v -> closePopup());
        go.setOnClickListener(v -> connectToTyped());
        address.setOnEditorActionListener(
                (v, action, event) -> {
                    if (action == EditorInfo.IME_ACTION_GO) {
                        connectToTyped();
                    }
                    return action == EditorInfo.IME_ACTION_GO;
                });

        saved = getPreferences(MODE_PRIVATE);
        opener = new FileOpener(this);
        String last = saved.getString(SERVER, getString(R.string.default_server));
        address.setText(last);
        if (!webViewWorks() || last.isEmpty() || CHANGE_SERVER.equals(getIntent().getAction())) {
            return;
        }
        String page = state == null ? null : state.getString(PAGE);
        connect(last, ServerAddress.sameServer(last, page) ? page : ServerAddress.site(last));
    }

    /** New phones draw apps behind the status bar, the gesture bar and the keyboard. */
    private static WindowInsets keepClearOfBars(View view, WindowInsets insets) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Insets bars =
                    insets.getInsets(
                            WindowInsets.Type.systemBars()
                                    | WindowInsets.Type.displayCutout()
                                    | WindowInsets.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsets.CONSUMED;
        }
        return insets;
    }

    /** Asks the engine itself. Its package is not always known before the first page. */
    private boolean webViewWorks() {
        Matcher engine;
        try {
            engine = ENGINE.matcher(WebSettings.getDefaultUserAgent(this));
        } catch (RuntimeException e) {
            // Android has no better name for a WebView that is missing or turned off.
            say(getString(R.string.no_webview));
            go.setEnabled(false);
            return false;
        }
        int version = engine.find() ? Integer.parseInt(engine.group(1)) : OLDEST_WEBVIEW;
        if (version < OLDEST_WEBVIEW) {
            say(getString(R.string.old_webview, version));
            go.setEnabled(false);
            return false;
        }
        return true;
    }

    // ---- Connecting

    private void connectToTyped() {
        try {
            String typed = ServerAddress.parse(address.getText().toString());
            address.setText(typed);
            getSystemService(InputMethodManager.class).hideSoftInputFromWindow(address.getWindowToken(), 0);
            connect(typed, ServerAddress.site(typed));
        } catch (ServerAddress.Invalid e) {
            boolean https = e.problem == ServerAddress.Problem.NEEDS_HTTPS;
            say(getString(https ? R.string.needs_https : R.string.not_an_address));
        }
    }

    private void connect(String to, String page) {
        message.setVisibility(View.GONE);
        form.setVisibility(View.GONE);
        go.setEnabled(false);
        go.setText(getString(R.string.connecting, Uri.parse(to).getHost()));
        attempt++;
        check(to, page, attempt);
    }

    private void check(String to, String page, int mine) {
        if (isDestroyed() || mine != attempt) {
            return;
        }
        background.execute(
                () -> {
                    ServerCheck.Result result = ServerCheck.run(to);
                    runOnUiThread(() -> checked(to, page, mine, result));
                });
    }

    private void checked(String to, String page, int mine, ServerCheck.Result result) {
        if (isDestroyed() || mine != attempt) {
            return;
        }
        if (result != ServerCheck.Result.OK && ServerAddress.sleeps(to)) {
            if (!waking) {
                open(to, to, true);
            }
            webScreen.postDelayed(() -> check(to, page, mine), WAKING_CHECK_MS);
            return;
        }
        if (result != ServerCheck.Result.OK) {
            int text =
                    switch (result) {
                        case NOT_EXAMREADY -> R.string.not_examready;
                        case DOWN -> R.string.server_down;
                        default -> R.string.unreachable;
                    };
            showConnect(getString(text, to));
            return;
        }
        saved.edit().putString(SERVER, to).apply();
        open(to, page, false);
    }

    private void open(String to, String page, boolean toWake) {
        closePopup();
        closeWeb();
        server = to;
        waking = toWake;
        wakeHint.setVisibility(toWake ? View.VISIBLE : View.GONE);
        web = newWebView();
        if (!toWake) {
            web.addJavascriptInterface(new PageBridge(this, this), PageBridge.NAME);
        }
        webScreen.addView(
                web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        web.loadUrl(page);
    }

    /** Shows the form, with the reason if something went wrong. */
    private void showConnect(String reason) {
        attempt++;
        closePopup();
        closeWeb();
        webScreen.setVisibility(View.GONE);
        connectScreen.setVisibility(View.VISIBLE);
        form.setVisibility(View.VISIBLE);
        go.setEnabled(true);
        go.setText(R.string.connect);
        if (reason == null) {
            message.setVisibility(View.GONE);
        } else {
            say(reason);
        }
    }

    private void say(String reason) {
        message.setText(reason);
        message.setVisibility(View.VISIBLE);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (CHANGE_SERVER.equals(intent.getAction())) {
            showConnect(null);
        }
    }

    // ---- The web app

    @SuppressLint("SetJavaScriptEnabled")
    private WebView newWebView() {
        WebView view = new WebView(this);
        WebView.setWebContentsDebuggingEnabled(
                (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0);
        view.setBackgroundColor(getColor(R.color.page));
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setSupportMultipleWindows(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        settings.setUserAgentString(settings.getUserAgentString() + " ExamReadyApp");
        view.setWebViewClient(new Pages());
        view.setWebChromeClient(new Windows());
        view.setDownloadListener(
                (url, agent, disposition, type, length) -> {
                    if (view == popup) {
                        closePopup();
                    }
                    if (ServerAddress.sameServer(server, url)) {
                        opener.open(url, disposition, type);
                    } else {
                        openOutside(Uri.parse(url));
                    }
                });
        return view;
    }

    private void closeWeb() {
        if (web != null) {
            webScreen.removeView(web);
            web.destroy();
            web = null;
            waking = false;
        }
    }

    private void closePopup() {
        popupScreen.setVisibility(View.GONE);
        if (popup != null) {
            popupHolder.removeView(popup);
            popup.destroy();
            popup = null;
        }
    }

    private void openOutside(Uri uri) {
        String scheme = uri.getScheme();
        if (!"https".equals(scheme) && !"http".equals(scheme) && !"mailto".equals(scheme)) {
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, R.string.no_app, Toast.LENGTH_LONG).show();
        }
    }

    private final class Pages extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            String url = request.getUrl().toString();
            Uri to = request.getUrl();
            if (ServerAddress.sameServer(server, url)
                    || url.equals("about:blank")
                    || (waking && ServerAddress.wakes(to.getScheme(), to.getHost()))) {
                return false;
            }
            if (view == popup) {
                // Not now: the WebView is still in the middle of this call.
                view.post(MainActivity.this::closePopup);
            }
            openOutside(to);
            return true;
        }

        @Override
        public void onPageStarted(WebView view, String url, Bitmap icon) {
            if (view == popup && !url.equals("about:blank")) {
                popupScreen.setVisibility(View.VISIBLE);
            }
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (view != web || !(waking || ServerAddress.sameServer(server, url))) {
                return;
            }
            if (!waking) {
                view.evaluateJavascript(PageBridge.SCRIPT, null);
                // The page renews the sign-in as it opens. Save the new one soon: the server ends
                // the session when it sees the old one again.
                view.postDelayed(() -> CookieManager.getInstance().flush(), SAVE_SIGN_IN_MS);
            }
            connectScreen.setVisibility(View.GONE);
            webScreen.setVisibility(View.VISIBLE);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) {
                failed(view);
            }
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            handler.cancel();
            failed(view);
        }

        private void failed(WebView view) {
            view.post(
                    () -> {
                        if (view == popup) {
                            closePopup();
                        } else if (view == web) {
                            showConnect(
                                    ServerAddress.sleeps(server)
                                            ? getString(R.string.offline)
                                            : getString(R.string.unreachable, server));
                        }
                    });
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            // Android stops the page's process when memory runs out. Load the page again.
            String page = web == null || waking ? null : web.getUrl();
            closePopup();
            closeWeb();
            if (server != null) {
                webScreen.setVisibility(View.GONE);
                connectScreen.setVisibility(View.VISIBLE);
                connect(server, ServerAddress.sameServer(server, page) ? page : ServerAddress.site(server));
            }
            return true;
        }
    }

    private final class Windows extends WebChromeClient {
        @Override
        public boolean onCreateWindow(WebView view, boolean dialog, boolean tapped, Message result) {
            if (!tapped || view != web) {
                return false;
            }
            closePopup();
            popup = newWebView();
            popupHolder.addView(popup);
            ((WebView.WebViewTransport) result.obj).setWebView(popup);
            result.sendToTarget();
            return true;
        }

        @Override
        public void onCloseWindow(WebView view) {
            if (view == popup) {
                view.post(MainActivity.this::closePopup);
            }
        }

        @Override
        public boolean onShowFileChooser(
                WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (picking != null) {
                picking.onReceiveValue(null);
            }
            picking = callback;
            // Any type: many phones do not know the type of an Office file. The server checks it.
            Intent pick =
                    new Intent(Intent.ACTION_GET_CONTENT)
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .setType("*/*")
                            .putExtra(
                                    Intent.EXTRA_ALLOW_MULTIPLE,
                                    params.getMode() != FileChooserParams.MODE_OPEN);
            try {
                startActivityForResult(pick, PICK_FILES);
            } catch (ActivityNotFoundException e) {
                picking = null;
                callback.onReceiveValue(null);
            }
            return true;
        }
    }

    // ---- Files and printing

    @Override
    public void onPrint() {
        if (web != null) {
            getSystemService(PrintManager.class)
                    .print(
                            getString(R.string.app_name),
                            web.createPrintDocumentAdapter(getString(R.string.app_name)),
                            new PrintAttributes.Builder().build());
        }
    }

    @Override
    public void onFile(File file, String name) {
        if (file == null) {
            Toast.makeText(this, R.string.not_saved, Toast.LENGTH_LONG).show();
            return;
        }
        fileToSave = file;
        Intent create =
                new Intent(Intent.ACTION_CREATE_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE)
                        .setType(name.endsWith(".zip") ? "application/zip" : "application/octet-stream")
                        .putExtra(Intent.EXTRA_TITLE, name);
        try {
            startActivityForResult(create, SAVE_FILE);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, R.string.not_saved, Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == PICK_FILES && picking != null) {
            picking.onReceiveValue(result == RESULT_OK ? picked(data) : null);
            picking = null;
        } else if (request == SAVE_FILE && fileToSave != null) {
            File from = fileToSave;
            fileToSave = null;
            Uri to = result == RESULT_OK && data != null ? data.getData() : null;
            background.execute(() -> save(from, to));
        }
    }

    private static Uri[] picked(Intent data) {
        if (data == null) {
            return null;
        }
        if (data.getClipData() == null) {
            return data.getData() == null ? null : new Uri[] {data.getData()};
        }
        Uri[] files = new Uri[data.getClipData().getItemCount()];
        for (int i = 0; i < files.length; i++) {
            files[i] = data.getClipData().getItemAt(i).getUri();
        }
        return files;
    }

    /** Copies the file to where the person chose. The copy in the app goes away in any case. */
    private void save(File from, Uri to) {
        int text = R.string.saved;
        try (InputStream in = Files.newInputStream(from.toPath());
                OutputStream out = to == null ? null : getContentResolver().openOutputStream(to)) {
            if (out != null) {
                byte[] buffer = new byte[64 * 1024];
                int count;
                while ((count = in.read(buffer)) != -1) {
                    out.write(buffer, 0, count);
                }
            }
        } catch (IOException | SecurityException e) {
            text = R.string.not_saved;
        }
        from.delete();
        if (to != null) {
            int said = text;
            runOnUiThread(() -> Toast.makeText(this, said, Toast.LENGTH_LONG).show());
        }
    }

    // ---- Life of the screen

    @SuppressLint("GestureBackNavigation") // Works up to the target version set in build.gradle.
    @Override
    public void onBackPressed() {
        if (popup != null) {
            if (popupScreen.getVisibility() == View.VISIBLE && popup.canGoBack()) {
                popup.goBack();
            } else {
                closePopup();
            }
        } else if (web != null && web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (web != null && !waking) {
            state.putString(PAGE, web.getUrl());
        }
    }

    @Override
    protected void onPause() {
        // Keeps the sign-in even if Android ends the app in the next second.
        CookieManager.getInstance().flush();
        leftAt = SystemClock.elapsedRealtime();
        super.onPause();
    }

    /** The server may have gone to sleep while the app stayed open in the background. */
    @Override
    protected void onRestart() {
        super.onRestart();
        boolean longAway = SystemClock.elapsedRealtime() - leftAt > LONG_AWAY_MS;
        if (web == null || waking || !longAway || !ServerAddress.sleeps(server)) {
            return;
        }
        String to = server;
        int mine = attempt;
        background.execute(
                () -> {
                    ServerCheck.Result result = ServerCheck.run(to);
                    // Without internet, or with an answer, what the student was doing stays there.
                    if (result == ServerCheck.Result.DOWN || result == ServerCheck.Result.NOT_EXAMREADY) {
                        runOnUiThread(() -> checked(to, ServerAddress.site(to), mine, result));
                    }
                });
    }

    @Override
    protected void onDestroy() {
        opener.stop();
        closePopup();
        closeWeb();
        background.shutdown();
        super.onDestroy();
    }
}
