package com.studentease.examready;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.webkit.URLUtil;
import android.widget.Toast;
import java.util.HashSet;
import java.util.Set;

/** Downloads a file such as a PDF, which a WebView cannot show, and opens it in the right app. */
final class FileOpener extends BroadcastReceiver {
    private final Activity activity;
    private final DownloadManager downloads;
    private final Set<Long> waiting = new HashSet<>();

    @SuppressLint("UnspecifiedRegisterReceiverFlag") // Older phones have no such flag.
    FileOpener(Activity activity) {
        this.activity = activity;
        downloads = activity.getSystemService(DownloadManager.class);
        IntentFilter done = new IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            // The message comes from the download service, which is another app.
            activity.registerReceiver(this, done, Context.RECEIVER_EXPORTED);
        } else {
            activity.registerReceiver(this, done);
        }
    }

    void stop() {
        activity.unregisterReceiver(this);
    }

    void open(String url, String disposition, String type) {
        String name = FileNames.from(disposition, URLUtil.guessFileName(url, disposition, type));
        DownloadManager.Request request =
                new DownloadManager.Request(Uri.parse(url))
                        .setTitle(name)
                        .setMimeType(type)
                        .setNotificationVisibility(
                                DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
        } else {
            // The public folder would need a permission on these older phones.
            request.setDestinationInExternalFilesDir(activity, Environment.DIRECTORY_DOWNLOADS, name);
        }
        try {
            waiting.add(downloads.enqueue(request));
            say(activity.getString(R.string.downloading, name));
        } catch (IllegalArgumentException | IllegalStateException | SecurityException e) {
            say(activity.getString(R.string.download_failed));
        }
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        long id = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1);
        if (!DownloadManager.ACTION_DOWNLOAD_COMPLETE.equals(intent.getAction()) || !waiting.remove(id)) {
            return;
        }
        Uri file = downloads.getUriForDownloadedFile(id);
        if (file == null) {
            say(activity.getString(R.string.download_failed));
            return;
        }
        Intent view =
                new Intent(Intent.ACTION_VIEW)
                        .setDataAndType(file, downloads.getMimeTypeForDownloadedFile(id))
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            activity.startActivity(view);
        } catch (ActivityNotFoundException e) {
            say(activity.getString(R.string.no_viewer));
        }
    }

    private void say(String text) {
        Toast.makeText(activity, text, Toast.LENGTH_LONG).show();
    }
}
