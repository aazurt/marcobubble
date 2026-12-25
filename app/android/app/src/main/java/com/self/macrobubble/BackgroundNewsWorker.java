package com.self.macrobubble;

import android.Manifest;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Base64;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.TimeZone;

import javax.crypto.Cipher;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

public class BackgroundNewsWorker extends Worker {
    private static final String TAG = "MacroBubbleBgWorker";
    public static final String PREFS_NAME = "marcobubble_bg_prefs";
    public static final String KEY_ACCESS_KEY = "access_key";
    public static final String KEY_NEWS_URL = "news_url";
    public static final String KEY_DATA_URL = "data_url";
    public static final String KEY_BG_ENABLED = "bg_enabled";
    public static final String KEY_DIGEST_ENABLED = "digest_enabled";
    private static final String KEY_SEEN_NEWS = "seen_news_keys";
    private static final String KEY_LAST_DIGEST_SLOT = "last_digest_slot";
    private static final String NEWS_CHANNEL_ID = "macrobubble_news_high";

    public BackgroundNewsWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull
    @Override
    public Result doWork() {
        Context ctx = getApplicationContext();
        SharedPreferences prefs = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        boolean bgEnabled = prefs.getBoolean(KEY_BG_ENABLED, true);
        boolean digestEnabled = prefs.getBoolean(KEY_DIGEST_ENABLED, true);
        if (!bgEnabled && !digestEnabled) {
            return Result.success();
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                return Result.success();
            }
        }

        String accessKey = prefs.getString(KEY_ACCESS_KEY, "");
        String newsUrl = prefs.getString(
                KEY_NEWS_URL,
                "https://aazurt.github.io/marcobubble/news_data.enc"
        );

        try {
            JSONObject newsPayload = fetchAndUnwrap(newsUrl, accessKey);
            if (newsPayload == null) {
                return Result.retry();
            }

            JSONArray items = newsPayload.optJSONArray("items");
            if (items == null || items.length() == 0) {
                return Result.success();
            }

            List<JSONObject> sorted = new ArrayList<>();
            for (int i = 0; i < items.length(); i++) {
                JSONObject obj = items.optJSONObject(i);
                if (obj != null) sorted.add(obj);
            }
            Collections.sort(sorted, (a, b) -> Long.compare(b.optLong("ts", 0L), a.optLong("ts", 0L)));

            ensureChannel(ctx);

            // 1. Breaking / new AI news push
            if (bgEnabled) {
                Set<String> seen = new HashSet<>(prefs.getStringSet(KEY_SEEN_NEWS, new HashSet<>()));
                boolean isFirst = seen.isEmpty();
                List<JSONObject> fresh = new ArrayList<>();
                for (JSONObject item : sorted) {
                    String k = itemKey(item);
                    if (!k.isEmpty() && !seen.contains(k)) {
                        fresh.add(item);
                    }
                }

                if (!fresh.isEmpty()) {
                    if (isFirst) {
                        // Seed seen keys on very first background run without spamming old items
                        for (JSONObject item : sorted) {
                            String k = itemKey(item);
                            if (!k.isEmpty()) seen.add(k);
                        }
                    } else {
                        if (fresh.size() <= 2) {
                            for (int i = 0; i < fresh.size(); i++) {
                                JSONObject item = fresh.get(i);
                                String title = impactPrefix(item) + item.optString("title_zh", item.optString("title", "最新财经大事"));
                                String takeaway = item.optString("takeaway", item.optString("summary_zh", ""));
                                String what = item.optString("what", "");
                                String big = takeaway;
                                if (!what.isEmpty() && !what.equals(takeaway)) {
                                    big = "结论：" + takeaway + "\n" + what;
                                }
                                postNotification(ctx, 3000 + i, title, takeaway, big);
                            }
                        } else {
                            JSONObject top = fresh.get(0);
                            StringBuilder sb = new StringBuilder();
                            int lim = Math.min(4, fresh.size());
                            for (int i = 0; i < lim; i++) {
                                JSONObject it = fresh.get(i);
                                sb.append(i + 1).append(". ")
                                  .append(it.optString("title_zh", it.optString("title", "")));
                                String tk = it.optString("takeaway", "");
                                if (!tk.isEmpty()) sb.append("：").append(tk);
                                if (i < lim - 1) sb.append("\n");
                            }
                            postNotification(
                                    ctx,
                                    3010,
                                    "最新大事摘要（新增 " + fresh.size() + " 条）",
                                    top.optString("title_zh", "") + " — " + top.optString("takeaway", ""),
                                    sb.toString()
                            );
                        }
                        for (JSONObject item : sorted) {
                            String k = itemKey(item);
                            if (!k.isEmpty()) seen.add(k);
                        }
                    }
                    // Trim stored keys to last 100
                    Set<String> trimmed = new HashSet<>();
                    int count = 0;
                    for (JSONObject item : sorted) {
                        String k = itemKey(item);
                        if (!k.isEmpty()) {
                            trimmed.add(k);
                            count++;
                        }
                    }
                    for (String old : seen) {
                        if (count >= 100) break;
                        if (trimmed.add(old)) count++;
                    }
                    prefs.edit().putStringSet(KEY_SEEN_NEWS, trimmed).apply();
                }
            }

            // 2. Daily 8:00 AM / 8:00 PM Beijing Time 30-second digest
            if (digestEnabled) {
                Calendar cal = Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"));
                int hour = cal.get(Calendar.HOUR_OF_DAY);
                String slotType = (hour == 8) ? "morning" : (hour == 20 ? "evening" : null);
                if (slotType != null) {
                    SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
                    sdf.setTimeZone(TimeZone.getTimeZone("Asia/Shanghai"));
                    String slotId = sdf.format(cal.getTime()) + "_" + slotType;
                    String lastSlot = prefs.getString(KEY_LAST_DIGEST_SLOT, "");
                    if (!slotId.equals(lastSlot)) {
                        String label = "morning".equals(slotType) ? "marcobubble 早报（30秒速览）" : "marcobubble 晚报（30秒速览）";
                        StringBuilder sb = new StringBuilder();
                        int lim = Math.min(3, sorted.size());
                        for (int i = 0; i < lim; i++) {
                            JSONObject it = sorted.get(i);
                            sb.append(i + 1).append(". ")
                              .append(it.optString("title_zh", it.optString("title", "")));
                            String tk = it.optString("takeaway", "");
                            if (!tk.isEmpty()) sb.append(" → ").append(tk);
                            if (i < lim - 1) sb.append("\n");
                        }
                        String summaryLine = sorted.get(0).optString("title_zh", "点击查看今日核心宏观简报");
                        postNotification(ctx, 3099, label, summaryLine, sb.toString());
                        prefs.edit().putString(KEY_LAST_DIGEST_SLOT, slotId).apply();
                    }
                }
            }

            return Result.success();
        } catch (Exception e) {
            Log.w(TAG, "Background fetch failed: " + e.getMessage());
            return Result.retry();
        }
    }

    private static String itemKey(JSONObject item) {
        String k = item.optString("key", "");
        if (!k.isEmpty()) return k;
        k = item.optString("url", "");
        if (!k.isEmpty()) return k;
        return item.optString("title_zh", item.optString("title", ""));
    }

    private static String impactPrefix(JSONObject item) {
        String impact = item.optString("impact", "");
        JSONArray assets = item.optJSONArray("affected_assets");
        String firstAsset = (assets != null && assets.length() > 0) ? assets.optString(0, "") : "";
        if ("偏利好".equals(impact)) return firstAsset.isEmpty() ? "【利好】" : "【利好" + firstAsset + "】";
        if ("偏利空".equals(impact)) return firstAsset.isEmpty() ? "【利空】" : "【利空" + firstAsset + "】";
        return item.optBoolean("is_breaking", false) ? "【突发】" : "【大事】";
    }

    private static JSONObject fetchAndUnwrap(String baseUrl, String accessKey) throws Exception {
        String sep = baseUrl.contains("?") ? "&" : "?";
        URL url = new URL(baseUrl + sep + "t=" + System.currentTimeMillis());
        HttpURLConnection conn = (HttpURLConnection) url.openConnection();
        conn.setConnectTimeout(12000);
        conn.setReadTimeout(15000);
        conn.setRequestProperty("Cache-Control", "no-cache");
        int code = conn.getResponseCode();
        if (code != 200) {
            conn.disconnect();
            return null;
        }
        StringBuilder sb = new StringBuilder();
        try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
        } finally {
            conn.disconnect();
        }

        JSONObject env = new JSONObject(sb.toString());
        if (!env.optBoolean("encrypted", false)) {
            return env.optJSONObject("data");
        }
        if (accessKey == null || accessKey.trim().isEmpty()) {
            return null;
        }
        byte[] salt = Base64.decode(env.getString("salt"), Base64.DEFAULT);
        byte[] iv = Base64.decode(env.getString("iv"), Base64.DEFAULT);
        byte[] ciphertext = Base64.decode(env.getString("ciphertext"), Base64.DEFAULT);
        int iter = env.optInt("iter", 100000);

        PBEKeySpec spec = new PBEKeySpec(accessKey.trim().toCharArray(), salt, iter, 256);
        SecretKeyFactory skf = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256");
        byte[] keyBytes = skf.generateSecret(spec).getEncoded();
        SecretKeySpec aesKey = new SecretKeySpec(keyBytes, "AES");

        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, aesKey, new GCMParameterSpec(128, iv));
        byte[] plain = cipher.doFinal(ciphertext);
        return new JSONObject(new String(plain, StandardCharsets.UTF_8));
    }

    private static void ensureChannel(Context ctx) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(NEWS_CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(
                        NEWS_CHANNEL_ID,
                        "大事摘要",
                        NotificationManager.IMPORTANCE_HIGH
                );
                ch.setDescription("重要财经新闻与每日早晚报后台推送");
                ch.enableVibration(true);
                nm.createNotificationChannel(ch);
            }
        }
    }

    private static void postNotification(Context ctx, int id, String title, String body, String bigText) {
        Intent intent = new Intent(ctx, MainActivity.class);
        intent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            flags |= PendingIntent.FLAG_IMMUTABLE;
        }
        PendingIntent pi = PendingIntent.getActivity(ctx, id, intent, flags);

        NotificationCompat.Builder builder = new NotificationCompat.Builder(ctx, NEWS_CHANNEL_ID)
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(bigText != null && !bigText.isEmpty() ? bigText : body))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(pi);

        NotificationManagerCompat.from(ctx).notify(id, builder.build());
    }
}
