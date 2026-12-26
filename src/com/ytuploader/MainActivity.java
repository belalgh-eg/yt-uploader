package com.ytuploader;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * YT Uploader 1.15 — واجهة «لوحة فوق خلفية» (فريم 4).
 *
 * الشاشة الرئيسية: لينك + وجهة واحدة مختارة + زرار كبير بينفّذ الوجهة دي.
 * الإعدادات شاشة لوحدها من الترس، وزرار الرجوع بيرجّع للرئيسية.
 *
 * تقدّم صادق: تشغيل GitHub ما بيبلّغش نسبة، فبنعرض حالته الحقيقية والوقت
 * اللي عدى بس. النسبة وشريط التقدّم لرفع ملف التليفون لوحده، لأن دي
 * العملية الوحيدة اللي بنعرف بعتنا منها قد إيه فعلاً.
 */
public class MainActivity extends Activity {

    private static final String OWNER = "belalgh-eg";
    private static final String REPO = "yt-uploader";
    private static final String WORKFLOW = "upload.yml";
    private static final int VERSION_CODE = 16;
    private static final String VERSION_NAME = "1.15";
    private static final int PICK_FILE = 4711;

    // ألوان الفريم
    private static final int PURPLE_TOP = Color.parseColor("#26115F");
    private static final int PURPLE_LOW = Color.parseColor("#6347F2");
    private static final int PURPLE = Color.parseColor("#5B3DF5");
    private static final int CREAM = Color.parseColor("#F6F1E7");
    private static final int SEG_BG = Color.parseColor("#EAE3D4");
    private static final int HANDLE = Color.parseColor("#D9D1BE");
    private static final int INK = Color.parseColor("#17171C");
    private static final int BLACK_CARD = Color.parseColor("#15161B");
    private static final int MUTED = Color.parseColor("#7B766A");
    private static final int MUTED_DARK = Color.parseColor("#5A564C");
    private static final int LIME = Color.parseColor("#C9F26D");
    private static final int RED = Color.parseColor("#D64545");
    private static final int ON_PURPLE_SOFT = Color.parseColor("#CFC6FF");

    private SharedPreferences prefs;
    private Typeface bold;
    private Typeface regular;

    private ScrollView mainScroll;
    private ScrollView settingsScroll;
    private boolean inSettings = false;

    private EditText linkBox;
    private TextView typeLabel;
    private TextView[] segments = new TextView[3];
    private static final String[] DESTS = {"youtube", "gofile", "drive"};
    private String dest = "youtube";
    private boolean privateOn = false;
    private boolean shareOn = false;
    private TextView privacyValue;
    private TextView privacyDot;
    private TextView shareValue;
    private TextView shareDot;
    private View phoneCard;
    private TextView mainButton;

    private LinearLayout statusCard;
    private TextView status;
    private TextView stopButton;
    private TextView elapsed;
    private ProgressBar bar;
    private TextView percent;
    private TextView resultLink;
    private LinearLayout resultActions;
    private TextView downloadAction;

    private TextView tokenState;
    private TextView gofileState;

    private volatile boolean cancelled = false;
    private volatile long currentRunId = 0;
    private volatile int running = 0;          // 0 مفيش، 1 GitHub، 2 ملف من التليفون
    private long startedAt = 0;
    private String lastLink = null;
    private String lastDirect = null;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Runnable ticker = new Runnable() {
        public void run() {
            if (running != 1) return;
            long s = (System.currentTimeMillis() - startedAt) / 1000L;
            elapsed.setText(String.format(java.util.Locale.US, "%d:%02d", s / 60, s % 60));
            ui.postDelayed(this, 1000);
        }
    };

    // ================= أدوات رسم صغيرة =================

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private LinearLayout.LayoutParams lp(int w, int h) {
        return new LinearLayout.LayoutParams(w, h);
    }

    private LinearLayout.LayoutParams lp(int w, int h, float weight) {
        return new LinearLayout.LayoutParams(w, h, weight);
    }

    private GradientDrawable round(int color, int radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(radiusDp));
        return g;
    }

    private GradientDrawable roundTop(int color, int radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        float r = dp(radiusDp);
        g.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        return g;
    }

    /** تموّج لمسة خفيف من غير ما يبوّظ لون الخلفية. */
    private void ripple(View v, int radiusDp, int color) {
        v.setForeground(new RippleDrawable(
                ColorStateList.valueOf(color), null, round(Color.WHITE, radiusDp)));
        v.setClickable(true);
    }

    private TextView tv(String s, int sp, int color, boolean isBold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setTypeface(isBold ? bold : regular);
        t.setGravity(Gravity.RIGHT);
        return t;
    }

    private LinearLayout row() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    private LinearLayout col() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        return l;
    }

    private View spacerW(int wDp) {
        View v = new View(this);
        v.setLayoutParams(lp(dp(wDp), 1));
        return v;
    }

    private View flex() {
        View v = new View(this);
        v.setLayoutParams(lp(0, 1, 1f));
        return v;
    }

    /** خط من assets، وأي فشل في تحميله يرجّع خط النظام بدل ما يوقع التطبيق. */
    private Typeface fontOr(String path, Typeface fallback) {
        try {
            Typeface f = Typeface.createFromAsset(getAssets(), path);
            return f != null ? f : fallback;
        } catch (Throwable e) {
            return fallback;
        }
    }

    // ================= البداية =================

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("instinct", MODE_PRIVATE);
        bold = fontOr("fonts/NotoKufiArabic-Bold.ttf", Typeface.DEFAULT_BOLD);
        regular = fontOr("fonts/NotoKufiArabic-Regular.ttf", Typeface.DEFAULT);

        getWindow().setStatusBarColor(PURPLE_TOP);
        getWindow().setNavigationBarColor(CREAM);

        mainScroll = buildMain();
        settingsScroll = buildSettings();
        setContentView(mainScroll);

        if (token().isEmpty()) askToken();
    }

    @Override
    public void onBackPressed() {
        if (inSettings) showMain();
        else super.onBackPressed();
    }

    private void showMain() {
        inSettings = false;
        getWindow().setStatusBarColor(PURPLE_TOP);
        setContentView(mainScroll);
    }

    private void showSettings() {
        inSettings = true;
        refreshSettings();
        getWindow().setStatusBarColor(CREAM);
        setContentView(settingsScroll);
    }

    // ================= الشاشة الرئيسية =================

    private ScrollView buildMain() {
        LinearLayout root = col();
        GradientDrawable bg = new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{PURPLE_TOP, Color.parseColor("#3D21A3"), PURPLE_LOW});
        root.setBackground(bg);

        // --- الترس والإصدار ---
        LinearLayout top = row();
        top.setPadding(dp(14), dp(18), dp(20), 0);
        TextView ver = tv(VERSION_NAME, 13, ON_PURPLE_SOFT, false);
        ver.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        top.addView(ver);
        top.addView(flex());
        ImageView gear = new ImageView(this);
        gear.setImageResource(android.R.drawable.ic_menu_preferences);
        gear.setColorFilter(Color.WHITE);
        gear.setContentDescription("الإعدادات");
        gear.setPadding(dp(9), dp(9), dp(9), dp(9));
        gear.setLayoutParams(lp(dp(48), dp(48)));
        ripple(gear, 21, Color.parseColor("#33FFFFFF"));
        gear.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { showSettings(); }
        });
        top.addView(gear);
        root.addView(top, lp(-1, -2));

        // --- العنوان ---
        TextView head = tv("حط اللينك.\nوالباقي علينا.", 36, Color.WHITE, true);
        head.setIncludeFontPadding(true);
        head.setLineSpacing(dp(6), 1.12f);
        head.setPadding(0, dp(10), 0, dp(4));
        LinearLayout.LayoutParams hp = lp(-1, -2);
        hp.setMargins(dp(20), dp(6), dp(20), 0);
        root.addView(head, hp);

        // --- كارت اللينك ---
        LinearLayout linkCard = col();
        linkCard.setBackground(round(Color.WHITE, 22));
        linkCard.setElevation(dp(6));
        linkCard.setPadding(dp(18), dp(14), dp(18), dp(10));

        linkBox = new EditText(this);
        linkBox.setHint("https://www.facebook.com/reel/...");
        linkBox.setSingleLine(false);
        linkBox.setMaxLines(3);
        linkBox.setHorizontallyScrolling(false);
        linkBox.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI
                | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        linkBox.setTextColor(INK);
        linkBox.setHintTextColor(Color.parseColor("#A9A49A"));
        linkBox.setTextSize(15);
        linkBox.setTypeface(regular);
        linkBox.setBackground(null);
        linkBox.setPadding(0, dp(4), 0, dp(4));
        linkBox.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        linkBox.setTextDirection(View.TEXT_DIRECTION_LTR);
        linkBox.setGravity(Gravity.LEFT | Gravity.CENTER_VERTICAL);
        linkCard.addView(linkBox, lp(-1, -2));
        linkBox.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence c, int a, int b, int d) { }
            public void onTextChanged(CharSequence c, int a, int b, int d) { }
            public void afterTextChanged(Editable e) { updateType(); }
        });

        LinearLayout under = row();
        typeLabel = tv("—", 13, MUTED, false);
        under.addView(typeLabel, lp(0, -2, 1f));
        TextView paste = tv("الزق", 15, PURPLE, true);
        paste.setGravity(Gravity.CENTER);
        paste.setPadding(dp(16), dp(13), dp(16), dp(13));
        ripple(paste, 12, Color.parseColor("#225B3DF5"));
        paste.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { pasteFromClipboard(); }
        });
        under.addView(paste, lp(-2, -2));
        LinearLayout.LayoutParams up = lp(-1, -2);
        up.topMargin = dp(2);
        linkCard.addView(under, up);

        LinearLayout.LayoutParams lcp = lp(-1, -2);
        lcp.setMargins(dp(20), dp(18), dp(20), 0);
        root.addView(linkCard, lcp);

        // ================= اللوحة الكريمي =================
        LinearLayout sheet = col();
        sheet.setBackground(roundTop(CREAM, 28));
        sheet.setPadding(dp(20), dp(10), dp(20), dp(32));

        View handle = new View(this);
        handle.setBackground(round(HANDLE, 3));
        LinearLayout.LayoutParams hnp = lp(dp(44), dp(5));
        hnp.gravity = Gravity.CENTER_HORIZONTAL;
        sheet.addView(handle, hnp);

        // --- الوجهة ---
        LinearLayout seg = row();
        seg.setBackground(round(SEG_BG, 18));
        seg.setPadding(dp(5), dp(5), dp(5), dp(5));
        String[] segNames = {"يوتيوب", "gofile", "Drive"};
        for (int i = 0; i < 3; i++) {
            final int idx = i;
            TextView s = tv(segNames[i], 15, MUTED_DARK, false);
            s.setGravity(Gravity.CENTER);
            s.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    // مصدر يوتيوب أو gofile وجهته Drive، فالاختيار بيتثبت عليها
                    String platform = platformOf(linkBox.getText().toString().trim());
                    if ("youtube".equals(platform) || "gofile-source".equals(platform)) selectDest("drive");
                    else selectDest(DESTS[idx]);
                }
            });
            segments[i] = s;
            seg.addView(s, lp(0, dp(48), 1f));
        }
        LinearLayout.LayoutParams sp = lp(-1, -2);
        sp.topMargin = dp(18);
        sheet.addView(seg, sp);

        // --- الخصوصية والمشاركة ---
        LinearLayout cards = row();
        cards.setGravity(Gravity.TOP);

        OptionCard privCard = optionCard("الخصوصية");
        privacyValue = privCard.value;
        privacyDot = privCard.dot;
        privCard.root.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { privateOn = !privateOn; refreshOptions(); }
        });
        cards.addView(privCard.root, lp(0, -2, 1f));
        cards.addView(spacerW(12));

        OptionCard shCard = optionCard("المشاركة");
        shareValue = shCard.value;
        shareDot = shCard.dot;
        shCard.root.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { shareOn = !shareOn; refreshOptions(); }
        });
        cards.addView(shCard.root, lp(0, -2, 1f));

        LinearLayout.LayoutParams cp = lp(-1, -2);
        cp.topMargin = dp(14);
        sheet.addView(cards, cp);
        refreshOptions();

        // --- ملف من التليفون ---
        LinearLayout black = row();
        black.setBackground(round(BLACK_CARD, 18));
        black.setPadding(dp(18), 0, dp(18), 0);
        ImageView fileIcon = new ImageView(this);
        fileIcon.setImageResource(android.R.drawable.ic_menu_upload);
        fileIcon.setColorFilter(Color.WHITE);
        black.addView(fileIcon, lp(dp(20), dp(20)));
        black.addView(spacerW(10));
        black.addView(tv("ملف من التليفون", 16, Color.WHITE, true), lp(-2, -2));
        black.addView(flex());
        TextView toGofile = tv("← gofile", 14, Color.parseColor("#9A9AA3"), false);
        toGofile.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        toGofile.setGravity(Gravity.LEFT);
        black.addView(toGofile, lp(-2, -2));
        ripple(black, 18, Color.parseColor("#33FFFFFF"));
        black.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { if (running == 0) pickFile(); }
        });
        phoneCard = black;
        LinearLayout.LayoutParams bp = lp(-1, dp(68));
        bp.topMargin = dp(14);
        sheet.addView(black, bp);

        // --- الحالة ---
        statusCard = buildStatusCard();
        LinearLayout.LayoutParams stp = lp(-1, -2);
        stp.topMargin = dp(12);
        sheet.addView(statusCard, stp);

        // فراغ بيتمدّد: الزرار الكبير يفضل تحت قريب من صباعك
        View grow = new View(this);
        sheet.addView(grow, lp(-1, 0, 1f));

        // --- الزرار الكبير ---
        mainButton = tv("ارفع على يوتيوب", 18, INK, true);
        mainButton.setGravity(Gravity.CENTER);
        mainButton.setBackground(round(LIME, 20));
        mainButton.setElevation(dp(3));
        ripple(mainButton, 20, Color.parseColor("#2217171C"));
        mainButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { if (running == 0) startJob(dest); }
        });
        LinearLayout.LayoutParams mp = lp(-1, dp(68));
        mp.topMargin = dp(16);
        sheet.addView(mainButton, mp);

        // --- سطر تحت هادي ---
        LinearLayout quiet = row();
        TextView qToken = quietLink("توكن GitHub");
        TextView qGofile = quietLink("حساب gofile");
        quiet.addView(qToken, lp(0, -2, 1f));
        quiet.addView(qGofile, lp(0, -2, 1f));
        LinearLayout.LayoutParams qp = lp(-1, -2);
        qp.topMargin = dp(8);
        sheet.addView(quiet, qp);

        LinearLayout.LayoutParams shp = lp(-1, 0, 1f);
        shp.topMargin = dp(22);
        root.addView(sheet, shp);

        selectDest("youtube");

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(CREAM);
        scroll.addView(root, new ScrollView.LayoutParams(-1, -2));
        return scroll;
    }

    private TextView quietLink(String s) {
        TextView t = tv(s, 14, MUTED, false);
        t.setGravity(Gravity.CENTER);
        t.setPadding(0, dp(10), 0, dp(10));
        ripple(t, 12, Color.parseColor("#1A17171C"));
        t.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { showSettings(); }
        });
        return t;
    }

    /** كارت اختيار وقيمته ونقطته. مفيش setTag برقم: أندرويد بيرفض أي مفتاح
     *  مش معرّف مورد (IllegalArgumentException) — ده كان بيقفل التطبيق أول ما يفتح في 1.12. */
    private static class OptionCard {
        LinearLayout root;
        TextView value;
        TextView dot;
    }

    /** كارت اختيار: عنوان صغير فوق، وقيمة + نقطة تحت. اللمسة على الكارت كله. */
    private OptionCard optionCard(String label) {
        LinearLayout c = col();
        c.setBackground(round(Color.WHITE, 18));
        c.setElevation(dp(1));
        c.setPadding(dp(16), dp(17), dp(16), dp(17));
        c.addView(tv(label, 13, MUTED, false), lp(-1, -2));
        LinearLayout r = row();
        TextView value = tv("", 17, INK, true);
        TextView dot = tv("○", 14, Color.parseColor("#C7BFA9"), false);
        r.addView(value, lp(-2, -2));
        r.addView(spacerW(7));
        r.addView(dot, lp(-2, -2));
        LinearLayout.LayoutParams rp = lp(-1, -2);
        rp.topMargin = dp(6);
        c.addView(r, rp);
        ripple(c, 18, Color.parseColor("#1A5B3DF5"));
        OptionCard o = new OptionCard();
        o.root = c;
        o.value = value;
        o.dot = dot;
        return o;
    }

    private void refreshOptions() {
        privacyValue.setText(privateOn ? "خاص" : "عام");
        shareValue.setText(shareOn ? "مفتوحة" : "مقفولة");
        privacyDot.setText(privateOn ? "●" : "○");
        privacyDot.setTextColor(privateOn ? PURPLE : Color.parseColor("#C7BFA9"));
        shareDot.setText(shareOn ? "●" : "○");
        shareDot.setTextColor(shareOn ? PURPLE : Color.parseColor("#C7BFA9"));
    }

    private void selectDest(String d) {
        dest = d;
        for (int i = 0; i < 3; i++) {
            boolean on = DESTS[i].equals(d);
            segments[i].setBackground(on ? round(Color.WHITE, 14) : null);
            segments[i].setElevation(on ? dp(2) : 0);
            segments[i].setTextColor(on ? INK : MUTED_DARK);
            segments[i].setTypeface(on ? bold : regular);
            ripple(segments[i], 14, Color.parseColor("#1A17171C"));
        }
        mainButton.setText("gofile".equals(d) ? "ارفع اللينك على gofile"
                : "drive".equals(d) ? "ارفع اللينك على Google Drive"
                : "ارفع على يوتيوب");
    }

    // ================= كارت الحالة =================

    private LinearLayout buildStatusCard() {
        LinearLayout c = col();
        c.setBackground(round(Color.WHITE, 18));
        c.setElevation(dp(1));
        c.setPadding(dp(16), dp(14), dp(16), dp(14));
        c.setVisibility(View.GONE);

        LinearLayout top = row();
        top.setGravity(Gravity.TOP);
        status = tv("", 15, INK, true);
        status.setLineSpacing(dp(3), 1.0f);
        top.addView(status, lp(0, -2, 1f));
        top.addView(spacerW(10));
        percent = tv("", 15, INK, true);
        percent.setVisibility(View.GONE);
        top.addView(percent, lp(-2, -2));
        stopButton = tv("إيقاف", 15, RED, true);
        stopButton.setGravity(Gravity.CENTER);
        stopButton.setPadding(dp(12), dp(12), dp(12), dp(12));
        stopButton.setVisibility(View.GONE);
        ripple(stopButton, 12, Color.parseColor("#22D64545"));
        stopButton.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { stopJob(); }
        });
        top.addView(stopButton, lp(-2, -2));
        c.addView(top, lp(-1, -2));

        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        bar.setProgress(0);
        bar.setProgressTintList(ColorStateList.valueOf(PURPLE));
        bar.setProgressBackgroundTintList(ColorStateList.valueOf(Color.parseColor("#E7E0CF")));
        bar.setVisibility(View.GONE);
        LinearLayout.LayoutParams bap = lp(-1, dp(8));
        bap.topMargin = dp(10);
        c.addView(bar, bap);

        elapsed = tv("", 13, MUTED, false);
        elapsed.setVisibility(View.GONE);
        LinearLayout.LayoutParams elp = lp(-1, -2);
        elp.topMargin = dp(6);
        c.addView(elapsed, elp);

        resultLink = tv("", 13, MUTED_DARK, false);
        resultLink.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        resultLink.setTextDirection(View.TEXT_DIRECTION_LTR);
        resultLink.setGravity(Gravity.LEFT);
        resultLink.setTextIsSelectable(true);
        resultLink.setVisibility(View.GONE);
        LinearLayout.LayoutParams rlp = lp(-1, -2);
        rlp.topMargin = dp(10);
        c.addView(resultLink, rlp);

        resultActions = row();
        resultActions.setVisibility(View.GONE);
        TextView copy = action("نسخ");
        copy.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                if (lastLink == null) return;
                copyToClipboard(lastLink);
                Toast.makeText(MainActivity.this, "اتنسخ", Toast.LENGTH_SHORT).show();
            }
        });
        TextView open = action("فتح");
        open.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { openLink(); }
        });
        downloadAction = action("نزّل الملف على التليفون");
        downloadAction.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { downloadFile(); }
        });
        resultActions.addView(copy, lp(-2, -2));
        resultActions.addView(dot());
        resultActions.addView(open, lp(-2, -2));
        resultActions.addView(dot());
        resultActions.addView(downloadAction, lp(-2, -2));
        LinearLayout.LayoutParams rap = lp(-1, -2);
        rap.topMargin = dp(4);
        c.addView(resultActions, rap);
        return c;
    }

    private TextView action(String s) {
        TextView t = tv(s, 14, PURPLE, true);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(10), dp(13), dp(10), dp(13));
        ripple(t, 10, Color.parseColor("#225B3DF5"));
        return t;
    }

    private TextView dot() {
        TextView t = tv("·", 14, MUTED, false);
        t.setGravity(Gravity.CENTER);
        return t;
    }

    private void say(final String s) {
        runOnUiThread(new Runnable() {
            public void run() {
                statusCard.setVisibility(View.VISIBLE);
                status.setText(s);
            }
        });
    }

    /** بداية عملية: إيقاف يظهر، النتيجة القديمة تتشال، الزراير تتقفل. */
    private void beginRun(int kind) {
        running = kind;
        cancelled = false;
        lastLink = null;
        lastDirect = null;
        startedAt = System.currentTimeMillis();
        statusCard.setVisibility(View.VISIBLE);
        stopButton.setVisibility(View.VISIBLE);
        resultLink.setVisibility(View.GONE);
        resultActions.setVisibility(View.GONE);
        mainButton.setAlpha(0.45f);
        phoneCard.setAlpha(0.45f);
        if (kind == 1) {
            // GitHub ما بيبلّغش نسبة: مفيش شريط ولا رقم مخترع
            bar.setVisibility(View.GONE);
            percent.setVisibility(View.GONE);
            elapsed.setText("0:00");
            elapsed.setVisibility(View.VISIBLE);
            ui.removeCallbacks(ticker);
            ui.postDelayed(ticker, 1000);
        } else {
            elapsed.setVisibility(View.GONE);
            bar.setProgress(0);
            bar.setVisibility(View.VISIBLE);
            percent.setText("0%");
            percent.setVisibility(View.VISIBLE);
        }
    }

    private void endRun() {
        runOnUiThread(new Runnable() {
            public void run() {
                running = 0;
                ui.removeCallbacks(ticker);
                stopButton.setVisibility(View.GONE);
                bar.setVisibility(View.GONE);
                percent.setVisibility(View.GONE);
                elapsed.setVisibility(View.GONE);
                mainButton.setAlpha(1f);
                phoneCard.setAlpha(1f);
            }
        });
    }

    private void showResult(final String link, final String direct) {
        lastLink = link;
        lastDirect = direct;
        runOnUiThread(new Runnable() {
            public void run() {
                resultLink.setText(link);
                resultLink.setVisibility(View.VISIBLE);
                resultActions.setVisibility(View.VISIBLE);
                // التنزيل بس لما فيه لينك مباشر فعلاً، والنقطة اللي قبله معاه
                downloadAction.setVisibility(direct != null ? View.VISIBLE : View.GONE);
                resultActions.getChildAt(3).setVisibility(
                        direct != null ? View.VISIBLE : View.GONE);
            }
        });
    }

    private void openLink() {
        if (lastLink == null) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(lastLink)));
        } catch (Exception e) {
            say("مش قادر أفتح اللينك: " + e.getMessage());
        }
    }

    private void pasteFromClipboard() {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        String text = "";
        if (cm != null && cm.hasPrimaryClip() && cm.getPrimaryClip().getItemCount() > 0) {
            CharSequence cs = cm.getPrimaryClip().getItemAt(0).coerceToText(this);
            if (cs != null) text = cs.toString().trim();
        }
        if (text.isEmpty()) { say("مفيش حاجة في الكليب بورد."); return; }
        Matcher m = Pattern.compile("https?://\\S+").matcher(text);
        linkBox.setText(m.find() ? m.group() : text);
        linkBox.setSelection(0);
        updateType();
    }

    // ================= الإعدادات =================

    private ScrollView buildSettings() {
        LinearLayout root = col();
        root.setBackgroundColor(CREAM);
        root.setPadding(dp(20), dp(14), dp(20), dp(24));

        LinearLayout top = row();
        TextView back = tv("→", 22, INK, true);
        back.setGravity(Gravity.CENTER);
        back.setContentDescription("رجوع");
        back.setPadding(dp(12), dp(6), dp(12), dp(6));
        ripple(back, 14, Color.parseColor("#1A17171C"));
        back.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { showMain(); }
        });
        top.addView(back, lp(-2, -2));
        top.addView(spacerW(6));
        top.addView(tv("الإعدادات", 24, INK, true), lp(-2, -2));
        root.addView(top, lp(-1, -2));

        // توكن GitHub
        LinearLayout tc = col();
        tc.setBackground(round(Color.WHITE, 18));
        tc.setElevation(dp(1));
        tc.setPadding(dp(18), dp(16), dp(18), dp(16));
        tc.addView(tv("توكن GitHub", 16, INK, true), lp(-1, -2));
        tokenState = tv("", 13, MUTED, false);
        LinearLayout.LayoutParams tsp = lp(-1, -2);
        tsp.topMargin = dp(5);
        tc.addView(tokenState, tsp);
        TextView change = settingsButton("تغيير توكن GitHub");
        change.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                if (token().isEmpty()) askToken();
                else changeTokenDialog();
            }
        });
        LinearLayout.LayoutParams chp = lp(-1, dp(52));
        chp.topMargin = dp(14);
        tc.addView(change, chp);
        LinearLayout.LayoutParams tcp = lp(-1, -2);
        tcp.topMargin = dp(20);
        root.addView(tc, tcp);

        // حساب gofile
        LinearLayout gc = col();
        gc.setBackground(round(Color.WHITE, 18));
        gc.setElevation(dp(1));
        gc.setPadding(dp(18), dp(16), dp(18), dp(16));
        gc.addView(tv("حساب gofile", 16, INK, true), lp(-1, -2));
        gofileState = tv("", 13, MUTED, false);
        LinearLayout.LayoutParams gsp = lp(-1, -2);
        gsp.topMargin = dp(5);
        gc.addView(gofileState, gsp);
        TextView reset = settingsButton("إعادة تعيين حساب gofile");
        reset.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                prefs.edit().remove("gofile_token").apply();
                refreshSettings();
                Toast.makeText(MainActivity.this,
                        "حساب gofile اتمسح — هيتعمل حساب جديد أول رفعة.",
                        Toast.LENGTH_LONG).show();
            }
        });
        LinearLayout.LayoutParams rsp = lp(-1, dp(52));
        rsp.topMargin = dp(14);
        gc.addView(reset, rsp);
        LinearLayout.LayoutParams gcp = lp(-1, -2);
        gcp.topMargin = dp(14);
        root.addView(gc, gcp);

        View grow = new View(this);
        root.addView(grow, lp(-1, 0, 1f));

        TextView ver = tv("الإصدار " + VERSION_NAME, 13, MUTED, false);
        ver.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams vp = lp(-1, -2);
        vp.topMargin = dp(24);
        root.addView(ver, vp);

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(CREAM);
        scroll.addView(root, new ScrollView.LayoutParams(-1, -2));
        return scroll;
    }

    private TextView settingsButton(String s) {
        TextView t = tv(s, 15, INK, true);
        t.setGravity(Gravity.CENTER);
        t.setBackground(round(SEG_BG, 14));
        ripple(t, 14, Color.parseColor("#1A17171C"));
        return t;
    }

    private void refreshSettings() {
        if (tokenState == null) return;
        tokenState.setText(token().isEmpty()
                ? "مش محفوظ" : "التوكن محفوظ على التليفون ✅");
        gofileState.setText(prefs.getString("gofile_token", "").isEmpty()
                ? "هيتعمل حساب جديد أول رفعة." : "محفوظ على التليفون");
    }

    // ================= التوكن =================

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
                    refreshSettings();
                }
            })
            .setNegativeButton("بعدين", null)
            .show();
    }

    private void changeTokenDialog() {
        new AlertDialog.Builder(this)
            .setTitle("توكن GitHub")
            .setMessage("التوكن محفوظ على تليفونك. تحب تمسحه وتسجّل واحد جديد؟")
            .setPositiveButton("امسح وسجّل جديد", new android.content.DialogInterface.OnClickListener() {
                public void onClick(android.content.DialogInterface d, int w) {
                    prefs.edit().remove("token").apply();
                    refreshSettings();
                    askToken();
                }
            })
            .setNegativeButton("إلغاء", null)
            .show();
    }

    // ================= تشغيل GitHub =================

    private void startJob(String destination) {
        final String url = linkBox.getText().toString().trim();
        String platform = platformOf(url);
        if ("youtube".equals(platform) || "gofile-source".equals(platform)) destination = "drive";
        final String destFinal = destination;
        if (url.isEmpty()) { say("الصق لينك الأول."); return; }
        if (token().isEmpty()) { askToken(); return; }
        final boolean priv = privateOn;
        final boolean share = shareOn;
        currentRunId = 0;
        beginRun(1);
        say("gofile".equals(destFinal) ? "ببدأ التنزيل والرفع على gofile من GitHub…"
                : "drive".equals(destFinal) ? "ببدأ التنزيل والرفع على Google Drive من GitHub…"
                : "ببدأ التشغيل على GitHub…");
        new Thread(new Runnable() {
          public void run() {
            try {
                long t0 = System.currentTimeMillis() / 1000L;
                int code = dispatch(url, priv, share, destFinal);
                if (code != 204) {
                    say("فشل بدء التشغيل (HTTP " + code + ").\nاتأكد إن التوكن صح وعنده صلاحية Actions.");
                    return;
                }
                long runId = 0;
                for (int i = 0; i < 400; i++) {
                    Thread.sleep(6000);
                    if (cancelled) { say("اتوقف."); return; }
                    JSONObject run = latestRun(t0);
                    if (run == null) { say("مستني التشغيل يظهر…"); continue; }
                    runId = run.optLong("id");
                    currentRunId = runId;
                    String st = run.optString("status");
                    String cc = run.optString("conclusion");
                    if (!"completed".equals(st)) {
                        say("التشغيل " + runId + " — " + st + (cc.isEmpty() ? "" : " / " + cc));
                        continue;
                    }
                    String runUrl = "https://github.com/" + OWNER + "/" + REPO
                            + "/actions/runs/" + runId;
                    if (!"success".equals(cc)) {
                        String reason = reasonFromLogs(runId);
                        say(reason != null ? reason : "التشغيل فشل ومفيش سبب مكتوب في اللوج.");
                        showResult(runUrl, null);
                        return;
                    }
                    String marker = "gofile".equals(destFinal) ? "GOFILE https://"
                             : "drive".equals(destFinal) ? "DRIVE https://" : "WATCH https://";
                    // تنزيل لوج واحد للينك والمباشر، مش اتنين
                    String logs = logsWith(runId, marker);
                    String link = logs == null ? null : LogText.link(logs, marker);
                    String direct = logs == null || !"gofile".equals(destFinal)
                            ? null : LogText.link(logs, "GOFILE_DIRECT https://");
                    if (link != null) {
                        say("تم الرفع ✅\n(اتنسخ على الكليب بورد)");
                        final String l = link;
                        runOnUiThread(new Runnable() {
                            public void run() { copyToClipboard(l); }
                        });
                        showResult(link, direct);
                    } else {
                        say("التشغيل نجح بس ملقيتش سطر النتيجة في اللوج.");
                        showResult(runUrl, null);
                    }
                    return;
                }
                say("التشغيل لسه شغال. تابع هنا:");
                showResult("https://github.com/" + OWNER + "/" + REPO
                        + "/actions/runs/" + runId, null);
            } catch (Exception e) {
                say(cancelled ? "اتوقف." : "خطأ: " + e.getMessage());
            } finally {
                endRun();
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

    private int dispatch(String videoUrl, boolean priv, boolean share, String destination)
            throws Exception {
        HttpURLConnection c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                + "/actions/workflows/" + WORKFLOW + "/dispatches", "POST");
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json");
        JSONObject inputs = new JSONObject();
        inputs.put("video_url", videoUrl);
        inputs.put("privacy", priv ? "private" : "public");
        inputs.put("title", "");
        inputs.put("destination", destination);
        inputs.put("share", share ? "1" : "0");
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

    /**
     * لوج التشغيل، محاولة واحدة. null يعني لسه مش جاهز أو الطلب فشل.
     *
     * دي كانت المشكلة: التطبيق كان بيطلب اللوج مرة واحدة في نفس اللحظة اللي
     * فيها التشغيل بيبان completed، وGitHub ما بيكونش جهّز أرشيف اللوج لسه
     * فبيرجع 404. وكمان الرد أصلاً تحويلة 302 على لينك موقّع، والاعتماد على
     * إن HttpURLConnection يتبعها لوحده مع هيدر التوكن مش مضمون، فبقينا
     * نتبعها بإيدنا من غير ما نبعت التوكن لعنوان تاني.
     */
    private String fetchLogs(long runId) {
        HttpURLConnection c = null;
        try {
            c = open("https://api.github.com/repos/" + OWNER + "/" + REPO
                    + "/actions/runs/" + runId + "/logs", "GET");
            c.setInstanceFollowRedirects(false);
            int code = c.getResponseCode();
            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                String loc = c.getHeaderField("Location");
                c.disconnect();
                if (loc == null || !loc.startsWith("https://")) return null;
                c = (HttpURLConnection) new URL(loc).openConnection();
                c.setRequestMethod("GET");
                c.setConnectTimeout(20000);
                c.setReadTimeout(60000);
                code = c.getResponseCode();
            }
            if (code != 200) return null;
            ZipInputStream z = new ZipInputStream(c.getInputStream());
            StringBuilder all = new StringBuilder();
            ZipEntry e;
            byte[] buf = new byte[8192];
            while ((e = z.getNextEntry()) != null) {
                if (e.isDirectory()) continue;
                ByteArrayOutputStream bo = new ByteArrayOutputStream();
                int n;
                while ((n = z.read(buf)) > 0) bo.write(buf, 0, n);
                all.append(new String(bo.toByteArray(), StandardCharsets.UTF_8));
                all.append('\n');
            }
            z.close();
            return all.length() == 0 ? null : all.toString();
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** بيستنى اللوج يجهز بدل ما يحكم من أول محاولة: لحد حوالي دقيقة،
     *  وبيرجع آخر نسخة وصلت حتى لو العلامة مش فيها. */
    private String logsWith(long runId, String marker) {
        String last = null;
        for (int i = 0; i < 11; i++) {
            if (cancelled) return last;
            String t = fetchLogs(runId);
            if (t != null) {
                last = t;
                if (marker == null || t.contains(marker)) return t;
                // اللوج وصل كامل بس من غير العلامة: محاولتين كمان بس،
                // لأن الأرشيف ممكن يكون اتقفل قبل آخر خطوة ما تتكتب
                if (i >= 4) return t;
            }
            try { Thread.sleep(6000); } catch (InterruptedException e) { return last; }
        }
        return last;
    }

    /** سبب الفشل من اللوج. null بس لما اللوج نفسه ما وصلش أو مفيهوش سبب،
     *  وساعتها الشاشة بتوري لينك التشغيل على أي حال. */
    private String reasonFromLogs(long runId) {
        String last = null;
        for (int i = 0; i < 11; i++) {
            if (cancelled) break;
            String t = fetchLogs(runId);
            if (t != null) {
                last = t;
                String r = LogText.reason(t);
                if (r != null) return r;
                if (i >= 4) break;
            }
            try { Thread.sleep(6000); } catch (InterruptedException e) { break; }
        }
        return last == null ? null : LogText.reason(last);
    }

    private static String readAll(InputStream in) throws Exception {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
        return new String(bo.toByteArray(), StandardCharsets.UTF_8);
    }

    // ================= ملف من التليفون على gofile =================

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
        beginRun(2);
        if (size <= 0) {
            // الحجم مش معروف، فمفيش نسبة صادقة تتعرض
            bar.setVisibility(View.GONE);
            percent.setVisibility(View.GONE);
        }
        say("بيرفع " + name + " على gofile…");
        new Thread(new Runnable() {
            public void run() {
                try {
                    final String link = gofileUpload(uri, name, size);
                    say("تم الرفع على gofile ✅\n(اتنسخ على الكليب بورد)");
                    runOnUiThread(new Runnable() {
                        public void run() { copyToClipboard(link); }
                    });
                    showResult(link, null);
                } catch (Exception e) {
                    say(cancelled ? "اتوقف." : "فشل الرفع على gofile: " + e.getMessage());
                } finally {
                    endRun();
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
            if (cancelled) {
                in.close();
                c.disconnect();
                throw new Exception("اتوقف.");
            }
            os.write(buf, 0, n);
            sent += n;
            if (size > 0) {
                final int pct = (int) (100 * sent / size);
                if (pct != lastPct) {
                    lastPct = pct;
                    runOnUiThread(new Runnable() {
                        public void run() {
                            bar.setProgress(pct);
                            percent.setText(pct + "%");
                        }
                    });
                }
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

    private void stopJob() {
        cancelled = true;
        final long rid = currentRunId;
        final int kind = running;
        stopButton.setVisibility(View.GONE);
        say("بوقف العملية…");
        if (kind != 1) return;   // رفع التليفون بيقف من حلقة الإرسال نفسها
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
            Toast.makeText(this, "بينزّل في مجلد Downloads… (هيظهر إشعار بالتقدم)",
                    Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            say("فشل التنزيل: " + e.getMessage());
        }
    }

    // ================= نوع اللينك =================

    private String platformOf(String url) {
        String u = url == null ? "" : url.toLowerCase();
        // يوتيوب بالمضيف الحقيقي مش باحتواء النص: youtube.com.evil.com مش يوتيوب
        try {
            Uri uri = Uri.parse(url == null ? "" : url.trim());
            String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase();
            String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();
            if (("http".equals(scheme) || "https".equals(scheme))
                    && (host.equals("youtube.com") || host.endsWith(".youtube.com")
                        || host.equals("youtu.be") || host.endsWith(".youtu.be")
                        || host.equals("youtube-nocookie.com") || host.endsWith(".youtube-nocookie.com")))
                return "youtube";
            // gofile كمصدر تنزيل، غير gofile كوجهة رفع
            String path = uri.getPath() == null ? "" : uri.getPath();
            if (("http".equals(scheme) || "https".equals(scheme))
                    && (host.equals("gofile.io") || host.endsWith(".gofile.io"))
                    && path.matches("/d/[A-Za-z0-9]+/?"))
                return "gofile-source";
        } catch (Exception ignored) { }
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
        if (p.equals("youtube")) { name = "يوتيوب — مدعوم"; if (!"drive".equals(dest) && mainButton != null && segments[0] != null) selectDest("drive"); }
        else if (p.equals("gofile-source")) { name = "gofile — مدعوم"; if (!"drive".equals(dest) && mainButton != null && segments[0] != null) selectDest("drive"); }
        else if (p.equals("facebook")) name = "فيسبوك — مدعوم";
        else if (p.equals("tiktok")) name = "تيك توك — مدعوم";
        else if (p.equals("dailymotion")) name = "ديلي موشن — مدعوم";
        else if (p.equals("instagram")) name = "انستجرام — متجرّبش";
        else if (p.equals("vimeo")) name = "فيميو — متجرّبش بالكامل";
        else if (p.equals("drive")) name = "Google Drive — مدعوم";
        else if (p.equals("mp4")) name = "ملف مباشر (mp4) — مدعوم";
        else name = "—";
        typeLabel.setText(name);
        typeLabel.setTextColor(MUTED);
    }
}
