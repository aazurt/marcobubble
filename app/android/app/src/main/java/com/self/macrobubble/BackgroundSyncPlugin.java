package com.self.macrobubble;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;

import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.util.concurrent.TimeUnit;

@CapacitorPlugin(name = "BackgroundSync")
public class BackgroundSyncPlugin extends Plugin {
    private static final String WORK_NAME = "marcobubble_bg_news_sync";

    @PluginMethod
    public void configure(PluginCall call) {
        Context ctx = getContext();
        String accessKey = call.getString("accessKey", "");
        String newsUrl = call.getString("newsUrl", "https://aazurt.github.io/marcobubble/news_data.enc");
        String dataUrl = call.getString("dataUrl", "https://aazurt.github.io/marcobubble/dashboard_data.enc");
        boolean bgEnabled = Boolean.TRUE.equals(call.getBoolean("bgEnabled", true));
        boolean digestEnabled = Boolean.TRUE.equals(call.getBoolean("digestEnabled", true));

        SharedPreferences prefs = ctx.getSharedPreferences(BackgroundNewsWorker.PREFS_NAME, Context.MODE_PRIVATE);
        prefs.edit()
                .putString(BackgroundNewsWorker.KEY_ACCESS_KEY, accessKey != null ? accessKey : "")
                .putString(BackgroundNewsWorker.KEY_NEWS_URL, newsUrl)
                .putString(BackgroundNewsWorker.KEY_DATA_URL, dataUrl)
                .putBoolean(BackgroundNewsWorker.KEY_BG_ENABLED, bgEnabled)
                .putBoolean(BackgroundNewsWorker.KEY_DIGEST_ENABLED, digestEnabled)
                .apply();

        WorkManager wm = WorkManager.getInstance(ctx);
        if (bgEnabled || digestEnabled) {
            Constraints constraints = new Constraints.Builder()
                    .setRequiredNetworkType(NetworkType.CONNECTED)
                    .build();
            PeriodicWorkRequest req = new PeriodicWorkRequest.Builder(
                    BackgroundNewsWorker.class,
                    30,
                    TimeUnit.MINUTES
            )
                    .setConstraints(constraints)
                    .build();
            wm.enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, req);
        } else {
            wm.cancelUniqueWork(WORK_NAME);
        }

        call.resolve();
    }

    @PluginMethod
    public void runNow(PluginCall call) {
        Context ctx = getContext();
        Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build();
        OneTimeWorkRequest req = new OneTimeWorkRequest.Builder(BackgroundNewsWorker.class)
                .setConstraints(constraints)
                .build();
        WorkManager.getInstance(ctx).enqueue(req);
        call.resolve();
    }
}
