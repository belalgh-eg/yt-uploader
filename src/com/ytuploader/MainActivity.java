package com.ytuploader;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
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
import android.text.Editable;
import android.text.TextWatcher;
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
    private static final String REPO = "yt-uploader";
    private static final String WORKFLOW = "upload.yml";
    private static final int VERSION_CODE = 12;
    private static final String VERSION_NAME = "1.11";

    private EditText linkBox;
    private CheckBox privateBox;
    private CheckBox shareBox;
    private Button runButton;
    private TextView status;
    private SharedPreferences prefs;
    private Button gofileButton;
    private Button driveButton;
    private TextView typeLabel;
    private Button stopButton;
    private volatile boolean cancelled = false;
    private volatile long currentRunId = 0;
    private String lastDirect = null;
    private Button downloadButton;
    private static final int PICK_FILE = 4711;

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

        TextView ytNote = new TextView(this);
        ytNote.setText("يوتيوب: السيرفر بيحاول ينزّل منه، بس يوتيوب بيرفضه دلوقتي (محتاج كوكيز الحساب). لو فشل هتقولك السبب على الشاشة.");
        ytNote.setTextSize(12);
        ytNote.setTextColor(Color.parseColor("#f0b400"));
        ytNote.setPadding(0, 0, 0, 16);
        root.addView(ytNote);

        linkBox = new EditText(this);
        linkBox.setHint("https://www.facebook.com/reel/...");
        linkBox.setSingleLine(false);
        linkBox.setMinLines(2);
        linkBox.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        linkBox.setTextColor(Color.WHITE);
        linkBox.setHintTextColor(Color.parseColor("#6b7280"));
        root.addView(linkBox);

        typeLabel = new TextView(this);
        typeLabel.setTextSize(12);
        typeLabel.setTextColor(Color.parseColor("#9aa0a6"));
        typeLabel.setPadding(0, 6, 0, 12);
        typeLabel.setText("النوع: —");
        root.addView(typeLabel);

        linkBox.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence c, int a, int b, int d) { }
            public void onTextChanged(CharSequence c, int a, int b, int d) { }
            public void afterTextChanged(Editable e) { updateType(); }
        });

        privateBox = new CheckBox(this);
        privateBox.setText("ارفع الفيديو private");
        privateBox.setTextColor(Color.WHITE);
        privateBox.setChecked(false);
        root.addView(privateBox);

        privateBox = new CheckBox(this);
        privateBox.setText("ارفع الفيديو private");
        privateBox.setTextColor(Color.WHITE);
        privateBox.setChecked(false);
        root.addView(privateBox);

        runButton = new Button(this);
        runButton.setText("ارفع على يوتيوب");
        root.addView(runButton);


        gofileButton = new Button(this);
        gofileButton.setText("ارفع اللينك على gofile");
        root.addView(gofileButton);

        downloadButton = new Button(this);
        downloadButton.setText("نزّل الملف على التليفون");
        downloadButton.setVisibility(View.GONE);
        root.addView(downloadButton);
        downloadButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { downloadFile(); }
        });

        shareBox = new CheckBox(this);
        shareBox.setText("خلي الملف قابل للمشاركة (أي حد عنده اللينك)");
        shareBox.setTextColor(Color.WHITE);
        shareBox.setChecked(false);
        root.addView(shareBox);

        driveButton = new Button(this);
        driveButton.setText("ارفع اللينك على Google Drive");
        root.addView(driveButton);
        driveButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { startJob("drive"); }
        });

        stopButton = new Button(this);
        stopButton.setText("إيقاف العملية");
        root.addView(stopButton);
        stopButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { stopJob(); }
        });

        Button localGofile = new Button(this);
        localGofile.setText("ارفع ملف من التليفون على gofile");
        root.addView(localGofile);
        localGofile.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { pickFile(); }
        });

        Button changeToken = new Button(this);
        changeToken.setText("تغيير توكن GitHub");
        root.addView(changeToken);
        changeToken.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { changeTokenDialog(); }
        });

        Button resetGofile = new Button(this);
        resetGofile.setText("إعادة تعيين حساب gofile");
        root.addView(resetGofile);
        resetGofile.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                prefs.edit().remove("gofile_token").apply();
                say("حساب gofile اتمسح — هيتعمل حساب جديد أول رفعة.");
            }
        });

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
            public void onClick(View v) { startJob("youtube"); }
        });
        gofileButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { startJob("gofile"); }
        });

        say("الإصدار " + VERSION_NAME + (token().isEmpty() ? "" : " — التوكن محفوظ على التليفون ✅"));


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

    private void startJob(final String dest) {
        final String url = linkBox.getText().toString().trim();
        if (url.isEmpty()) { say("الصق لينك الأول."); return; }
        if (token().isEmpty()) { askToken(); return; }
        final boolean priv = privateBox.isChecked();
        cancelled = false;
        currentRunId = 0;
        runButton.setEnabled(false);
        if ("youtube".equals(platformOf(url))) {
            say("تحذير: يوتيوب بيرفض التنزيل من السيرفر دلوقتي (محتاج كوكيز الحساب). "
                + "هحاول برضه ولو رفض هيظهر السبب هنا.");
        }
        say("gofile".equals(dest) ? "ببدأ التنزيل والرفع على gofile من GitHub…"
                : "drive".equals(dest) ? "ببدأ التنزيل والرفع على Google Drive من GitHub…"
                : "ببدأ التشغيل على GitHub…");
        new Thread(new Runnable() {
          public void run() {
            try {
                long t0 = System.currentTimeMillis() / 1000L;
                int code = dispatch(url, priv, dest);
                if (code != 204) {
                    say("فشل بدء التشغيل (HTTP " + code + ").\nاتأكد إن التوكن صح وعنده صلاحية Actions.");
                    return;
                }
                long runId = 0;
                for (int i = 0; i < 90; i++) {
                    Thread.sleep(6000);
                    if (cancelled) { say("اتوقف."); return; }
                    JSONObject run = latestRun(t0);
                    if (run == null) { say("مستني التشغيل يظهر… (" + (i * 6) + "ث)"); continue; }
                    runId = run.optLong("id");
                    currentRunId = runId;
                    String st = run.optString("status");
                    String cc = run.optString("conclusion");
                    say("التشغيل " + runId + " — " + st + (cc.isEmpty() ? "" : " / " + cc) + "\n(" + (i * 6) + "ث)");
                    if ("completed".equals(st)) {
                        if (!"success".equals(cc)) {
                            say("التشغيل خلص بـ" + cc + ".\nالتفاصيل: https://github.com/" + OWNER + "/" + REPO + "/actions/runs/" + runId);
                            return;
                        }
                        String marker = "gofile".equals(dest) ? "GOFILE https://"
                                : "drive".equals(dest) ? "DRIVE https://" : "WATCH https://";
                        String link = linkFromLogs(runId, marker);
                        lastDirect = "gofile".equals(dest) ? linkFromLogs(runId, "GOFILE_DIRECT https://") : null;
                        if (link != null) {
                            say("تم الرفع ✅\n" + link + "\n\n(اتنسخ على الكليب بورد)");
                            copyToClipboard(link);
                            runOnUiThread(new Runnable() {
                                public void run() {
                                    downloadButton.setVisibility(lastDirect != null ? View.VISIBLE : View.GONE);
                                }
                            });
                        } else {
                            say("التشغيل نجح بس ملقيتش سطر النتيجة في اللوج.\nhttps://github.com/" + OWNER + "/" + REPO + "/actions/runs/" + runId);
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

    private int dispatch(String videoUrl, boolean priv, String dest) throws Exception {
        HttpURLConnection c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                + "/actions/workflows/" + WORKFLOW + "/dispatches", "POST");
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        JSONObject inputs = new JSONObject();
        inputs.put("video_url", videoUrl);
        inputs.put("privacy", priv ? "private" : "public");
        inputs.put("title", "");
        inputs.put("destination", dest);
        inputs.put("share", shareBox.isChecked() ? "1" : "0");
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

    private String linkFromLogs(long runId, String marker) throws Exception {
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
            int i = text.indexOf(marker);
            if (i >= 0) {
                int end = text.indexOf('\n', i);
                String line = end > 0 ? text.substring(i, end) : text.substring(i);
                found = line.substring(line.indexOf("https://")).trim();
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

    // ---------- gofile ----------
    private void pickFile() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"video/*", "application/octet-stream"});
        try {
            startActivityForResult(i, PICK_FILE);
        } catch (Exception e) {
            say("مش لاقي تطبيق ملفات على الجهاز: " + e.getMessage());
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != PICK_FILE || res != RESULT_OK || data == null || data.getData() == null) return;
        final Uri uri = data.getData();
        final String name = displayName(uri);
        final long size = displaySize(uri);
        say("بيرفع " + name + " على gofile…");
        new Thread(new Runnable() {
            public void run() {
                try {
                    String link = gofileUpload(uri, name, size);
                    say("تم الرفع على gofile ✅\n" + link + "\n\n(اتنسخ على الكليب بورد)");
                    runOnUiThread(new Runnable() {
                        public void run() { copyToClipboard(link); }
                    });
                } catch (Exception e) {
                    say("فشل الرفع على gofile: " + e.getMessage());
                } finally {
                    runOnUiThread(new Runnable() {
                        public void run() { runButton.setEnabled(true); }
                    });
                }
            }
        }).start();
    }

    private String displayName(Uri uri) {
        try (Cursor c = getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (i >= 0) return c.getString(i);
            }
        } catch (Exception ignored) { }
        return "file";
    }

    private long displaySize(Uri uri) {
        try (Cursor c = getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int i = c.getColumnIndex(OpenableColumns.SIZE);
                if (i >= 0 && !c.isNull(i)) return c.getLong(i);
            }
        } catch (Exception ignored) { }
        return -1;
    }

    private void copyToClipboard(String text) {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("gofile", text));
    }

    private String gofileToken() throws Exception {
        String t = prefs.getString("gofile_token", "");
        if (!t.isEmpty()) return t;
        HttpURLConnection c = (HttpURLConnection) new URL("https://api.gofile.io/accounts").openConnection();
        c.setRequestMethod("POST");
        c.setConnectTimeout(20000);
        c.setReadTimeout(40000);
        if (c.getResponseCode() != 200) throw new Exception("مش قادر أعمل حساب gofile مؤقت (HTTP " + c.getResponseCode() + ")");
        JSONObject o = new JSONObject(readAll(c.getInputStream()));
        c.disconnect();
        t = o.getJSONObject("data").getString("token");
        prefs.edit().putString("gofile_token", t).apply();
        return t;
    }

    private String gofileServer() throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL("https://api.gofile.io/servers").openConnection();
        c.setConnectTimeout(20000);
        c.setReadTimeout(40000);
        if (c.getResponseCode() != 200) throw new Exception("مش قادر أجيب سيرفر gofile");
        JSONObject o = new JSONObject(readAll(c.getInputStream()));
        c.disconnect();
        return o.getJSONObject("data").getJSONArray("servers").getJSONObject(0).getString("name");
    }

    private String gofileUpload(Uri uri, String name, long size) throws Exception {
        String token = gofileToken();
        String server = gofileServer();
        String boundary = "----instinct" + System.currentTimeMillis();
        String head = "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"file\"; filename=\"" + name.replace("\"", "") + "\"\r\n"
                + "Content-Type: application/octet-stream\r\n\r\n";
        String tail = "\r\n--" + boundary + "--\r\n";
        byte[] headB = head.getBytes(StandardCharsets.UTF_8);
        byte[] tailB = tail.getBytes(StandardCharsets.UTF_8);

        HttpURLConnection c = (HttpURLConnection) new URL("https://" + server + ".gofile.io/contents/uploadfile").openConnection();
        c.setRequestMethod("POST");
        c.setDoOutput(true);
        c.setConnectTimeout(20000);
        c.setReadTimeout(600000);
        c.setRequestProperty("Authorization", "Bearer " + token);
        c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
        if (size > 0) c.setFixedLengthStreamingMode(headB.length + size + tailB.length);
        else c.setChunkedStreamingMode(65536);

        OutputStream os = c.getOutputStream();
        os.write(headB);
        InputStream in = getContentResolver().openInputStream(uri);
        byte[] buf = new byte[65536];
        long sent = 0;
        int n;
        int lastPct = -1;
        while ((n = in.read(buf)) > 0) {
            os.write(buf, 0, n);
            sent += n;
            if (size > 0) {
                int pct = (int) (100 * sent / size);
                if (pct / 10 != lastPct / 10) { lastPct = pct; say("بيرفع على gofile… " + pct + "%"); }
            }
        }
        in.close();
        os.write(tailB);
        os.flush();
        os.close();
        int code = c.getResponseCode();
        String body = code >= 400 ? readAll(c.getErrorStream()) : readAll(c.getInputStream());
        c.disconnect();
        if (code != 200) throw new Exception("gofile رد " + code + ": " + body.substring(0, Math.min(200, body.length())));
        JSONObject o = new JSONObject(body);
        if (!"ok".equals(o.optString("status"))) throw new Exception("gofile رد: " + body.substring(0, Math.min(200, body.length())));
        return o.getJSONObject("data").getString("downloadPage");
    }


    private void changeTokenDialog() {
        new AlertDialog.Builder(this)
            .setTitle("توكن GitHub")
            .setMessage("التوكن محفوظ على تليفونك. تحب تمسحه وتسجّل واحد جديد؟")
            .setPositiveButton("امسح وسجّل جديد", new android.content.DialogInterface.OnClickListener() {
                public void onClick(android.content.DialogInterface d, int w) {
                    prefs.edit().remove("token").apply();
                    askToken();
                }
            })
            .setNegativeButton("إلغاء", null)
            .show();
    }

    private void stopJob() {
        cancelled = true;
        final long rid = currentRunId;
        say("بوقف العملية…");
        new Thread(new Runnable() {
            public void run() {
                try {
                    if (rid > 0) {
                        HttpURLConnection c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                                + "/actions/runs/" + rid + "/cancel", "POST");
                        int code = c.getResponseCode();
                        c.disconnect();
                        say(code == 202 || code == 204 ? "اتوقف." : "اتوقف محلياً (GitHub رد " + code + ").");
                    } else {
                        say("اتوقف.");
                    }
                } catch (Exception e) {
                    say("اتوقف محلياً (مش قادر أكنسل على GitHub: " + e.getMessage() + ")");
                }
                runOnUiThread(new Runnable() {
                    public void run() { runButton.setEnabled(true); }
                });
            }
        }).start();
    }

    private void downloadFile() {
        if (lastDirect == null) { say("مفيش ملف للتنزيل."); return; }
        try {
            DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
            DownloadManager.Request req = new DownloadManager.Request(Uri.parse(lastDirect));
            req.setTitle("YT Uploader — ملف");
            req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            req.setDestinationInExternalPublicDir(android.os.Environment.DIRECTORY_DOWNLOADS,
                    "yt-uploader-" + System.currentTimeMillis() + ".mp4");
            dm.enqueue(req);
            say("بينزّل في مجلد Downloads… (هيظهر إشعار بالتقدم)");
        } catch (Exception e) {
            say("فشل التنزيل: " + e.getMessage());
        }
    }


    private String platformOf(String url) {
        String u = url == null ? "" : url.toLowerCase();
        if (u.contains("youtu.be") || u.contains("youtube.com")) return "youtube";
        if (u.contains("facebook.com") || u.contains("fb.watch")) return "facebook";
        if (u.contains("tiktok.com")) return "tiktok";
        if (u.contains("dailymotion.com") || u.contains("dai.ly")) return "dailymotion";
        if (u.contains("instagram.com")) return "instagram";
        if (u.contains("vimeo.com")) return "vimeo";
        if (u.contains("drive.google.com")) return "drive";
        if (u.matches(".*\\.(mp4|mov|m4v|webm|mkv)(\\?.*)?$")) return "mp4";
        return "";
    }

    private void updateType() {
        if (typeLabel == null) return;
        String p = platformOf(linkBox.getText().toString().trim());
        String name;
        if (p.equals("youtube")) name = "يوتيوب — السيرفر بيرفضه حالياً (محتاج كوكيز الحساب)";
        else if (p.equals("facebook")) name = "فيسبوك — مدعوم";
        else if (p.equals("tiktok")) name = "تيك توك — مدعوم";
        else if (p.equals("dailymotion")) name = "ديلي موشن — مدعوم";
        else if (p.equals("instagram")) name = "انستجرام — متجرّبش";
        else if (p.equals("vimeo")) name = "فيميو — متجرّبش بالكامل";
        else if (p.equals("drive")) name = "Google Drive — مدعوم";
        else if (p.equals("mp4")) name = "ملف مباشر (mp4) — مدعوم";
        else name = "—";
        typeLabel.setText("النوع: " + name);
    }
}
