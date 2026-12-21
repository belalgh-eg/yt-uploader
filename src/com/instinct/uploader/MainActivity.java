package com.instinct.uploader;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

public class MainActivity extends Activity {

    private static final String OWNER = "belalgh-eg";
    private static final String REPO = "instinct-uploader";
    private static final String WORKFLOW = "upload.yml";

    private EditText linkBox;
    private CheckBox privateBox;
    private Button runButton;
    private TextView status;
    private SharedPreferences prefs;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("instinct", MODE_PRIVATE);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(48, 64, 48, 48);
        root.setBackgroundColor(Color.parseColor("#0f1115"));

        TextView title = new TextView(this);
        title.setText("رفع فيديو للقناة");
        title.setTextSize(22);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        TextView hint = new TextView(this);
        hint.setText("الصق لينك الفيديو. التنزيل والرفع بيحصلوا على GitHub، مش على التليفون.");
        hint.setTextSize(13);
        hint.setTextColor(Color.parseColor("#9aa0a6"));
        hint.setPadding(0, 12, 0, 24);
        root.addView(hint);

        linkBox = new EditText(this);
        linkBox.setHint("https://www.facebook.com/reel/...");
        linkBox.setSingleLine(false);
        linkBox.setMinLines(2);
        linkBox.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        linkBox.setTextColor(Color.WHITE);
        linkBox.setHintTextColor(Color.parseColor("#6b7280"));
        root.addView(linkBox);

        privateBox = new CheckBox(this);
        privateBox.setText("ارفع الفيديو private");
        privateBox.setTextColor(Color.WHITE);
        privateBox.setChecked(false);
        root.addView(privateBox);

        runButton = new Button(this);
        runButton.setText("Run");
        root.addView(runButton);

        status = new TextView(this);
        status.setText("");
        status.setTextSize(14);
        status.setTextColor(Color.parseColor("#e8eaed"));
        status.setPadding(0, 28, 0, 0);
        status.setTextIsSelectable(true);
        root.addView(status);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);

        runButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { start(); }
        });

        if (token().isEmpty()) askToken();
    }

    private String token() { return prefs.getString("token", ""); }

    private void askToken() {
        final EditText input = new EditText(this);
        input.setHint("github_pat_... (fine-grained, Actions: read and write)");
        input.setSingleLine(false);
        new AlertDialog.Builder(this)
            .setTitle("توكن GitHub مرة واحدة")
            .setMessage("التطبيق محتاج توكن من حسابك عشان يشغّل الـworkflow. بيتخزن على تليفونك بس.")
            .setView(input)
            .setPositiveButton("حفظ", new android.content.DialogInterface.OnClickListener() {
                public void onClick(android.content.DialogInterface d, int w) {
                    prefs.edit().putString("token", input.getText().toString().trim()).apply();
                }
            })
            .setNegativeButton("بعدين", null)
            .show();
    }

    private void say(final String s) {
        runOnUiThread(new Runnable() {
            public void run() { status.setText(s); }
        });
    }

    private void start() {
        final String url = linkBox.getText().toString().trim();
        if (url.isEmpty()) { say("الصق لينك الأول."); return; }
        if (token().isEmpty()) { askToken(); return; }
        final boolean priv = privateBox.isChecked();
        runButton.setEnabled(false);
        say("ببدأ التشغيل على GitHub…");
        new Thread(new Runnable() {
          public void run() {
            try {
                long t0 = System.currentTimeMillis() / 1000L;
                int code = dispatch(url, priv);
                if (code != 204) {
                    say("فشل بدء التشغيل (HTTP " + code + ").\nاتأكد إن التوكن صح وعنده صلاحية Actions.");
                    return;
                }
                long runId = 0;
                for (int i = 0; i < 90; i++) {
                    Thread.sleep(6000);
                    JSONObject run = latestRun(t0);
                    if (run == null) { say("مستني التشغيل يظهر… (" + (i * 6) + "ث)"); continue; }
                    runId = run.optLong("id");
                    String st = run.optString("status");
                    String cc = run.optString("conclusion");
                    say("التشغيل " + runId + " — " + st + (cc.isEmpty() ? "" : " / " + cc) + "\n(" + (i * 6) + "ث)");
                    if ("completed".equals(st)) {
                        if (!"success".equals(cc)) {
                            say("التشغيل خلص بـ" + cc + ".\nالتفاصيل: https://github.com/" + OWNER + "/" + REPO + "/actions/runs/" + runId);
                            return;
                        }
                        String watch = watchFromLogs(runId);
                        if (watch != null) {
                            say("تم الرفع ✅\n" + watch + "\n\nhttps://github.com/" + OWNER + "/" + REPO + "/actions/runs/" + runId);
                        } else {
                            say("التشغيل نجح بس ملقيتش سطر WATCH في اللوج.\nhttps://github.com/" + OWNER + "/" + REPO + "/actions/runs/" + runId);
                        }
                        return;
                    }
                }
                say("التشغيل لسه شغال. تابع هنا:\nhttps://github.com/" + OWNER + "/" + REPO + "/actions/runs/" + runId);
            } catch (Exception e) {
                say("خطأ: " + e.getMessage());
            } finally {
                runOnUiThread(new Runnable() {
                    public void run() { runButton.setEnabled(true); }
                });
            }
          }
        }).start();
    }

    private HttpURLConnection open(String u, String method) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        c.setRequestMethod(method);
        c.setRequestProperty("Authorization", "Bearer " + token());
        c.setRequestProperty("Accept", "application/vnd.github+json");
        c.setRequestProperty("X-GitHub-Api-Version", "2022-11-28");
        c.setRequestProperty("User-Agent", "instinct-uploader-app");
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        return c;
    }

    private int dispatch(String videoUrl, boolean priv) throws Exception {
        HttpURLConnection c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                + "/actions/workflows/" + WORKFLOW + "/dispatches", "POST");
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        JSONObject inputs = new JSONObject();
        inputs.put("video_url", videoUrl);
        inputs.put("privacy", priv ? "private" : "public");
        inputs.put("title", "");
        JSONObject body = new JSONObject();
        body.put("ref", "main");
        body.put("inputs", inputs);
        byte[] payload = body.toString().getBytes(StandardCharsets.UTF_8);
        try (OutputStream os = c.getOutputStream()) { os.write(payload); }
        int code = c.getResponseCode();
        c.disconnect();
        return code;
    }

    private JSONObject latestRun(long afterEpoch) throws Exception {
        HttpURLConnection c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                + "/actions/workflows/" + WORKFLOW + "/runs?per_page=5", "GET");
        if (c.getResponseCode() != 200) return null;
        String txt = readAll(c.getInputStream());
        c.disconnect();
        JSONObject o = new JSONObject(txt);
        org.json.JSONArray arr = o.optJSONArray("workflow_runs");
        if (arr == null) return null;
        for (int i = 0; i < arr.length(); i++) {
            JSONObject r = arr.getJSONObject(i);
            String created = r.optString("created_at");
            long ts = isoToEpoch(created);
            if (ts >= afterEpoch - 5) return r;
        }
        return null;
    }

    private static long isoToEpoch(String iso) {
        try {
            java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'");
            f.setTimeZone(java.util.TimeZone.getTimeZone("UTC"));
            return f.parse(iso).getTime() / 1000L;
        } catch (Exception e) { return 0; }
    }

    private String watchFromLogs(long runId) throws Exception {
        HttpURLConnection c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                + "/actions/runs/" + runId + "/logs", "GET");
        if (c.getResponseCode() != 200) return null;
        ZipInputStream z = new ZipInputStream(c.getInputStream());
        String found = null;
        ZipEntry e;
        byte[] buf = new byte[8192];
        while ((e = z.getNextEntry()) != null) {
            if (e.isDirectory()) continue;
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            int n;
            while ((n = z.read(buf)) > 0) bo.write(buf, 0, n);
            String text = new String(bo.toByteArray(), StandardCharsets.UTF_8);
            int i = text.indexOf("WATCH https://");
            if (i >= 0) {
                int end = text.indexOf('\n', i);
                String line = end > 0 ? text.substring(i, end) : text.substring(i);
                found = line.replace("WATCH ", "").trim();
                break;
            }
        }
        z.close();
        c.disconnect();
        return found;
    }

    private static String readAll(InputStream in) throws Exception {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
        return new String(bo.toByteArray(), StandardCharsets.UTF_8);
    }
}
