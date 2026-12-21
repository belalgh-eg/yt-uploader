package com.ytuploader;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * قراءة نص لوج GitHub Actions: سبب الفشل وسطر النتيجة.
 *
 * ملف لوحده من غير أندرويد عشان يتجرّب على الكمبيوتر بنص لوج حقيقي الشكل.
 * اللوج اللي GitHub بيبعته في الـzip مش نص نضيف: كل سطر قدامه طابع وقت،
 * وفيه أكواد ألوان و##[error]، والملف الواحد بيكرر الخطوات (ملف مجمّع
 * وملف لكل خطوة). القراءة هنا بتشتغل سطر سطر بعد تنضيف ده كله، مش
 * lastIndexOf على النص كله زي قبل كده.
 */
final class LogText {

    private static final Pattern ANSI = Pattern.compile("\\u001B\\[[0-9;]*[A-Za-z]");
    // طابع وقت Actions في أول السطر: 2026-12-21T02:30:11.1234567Z
    private static final Pattern STAMP =
            Pattern.compile("^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d+)?Z\\s+");
    private static final Pattern REASON = Pattern.compile("^(?:##\\[[^\\]]*\\])?REASON\\s+(.+)$");

    private LogText() { }

    private static String[] lines(String all) {
        if (all == null) return new String[0];
        String t = ANSI.matcher(all.replace("\uFEFF", "")).replaceAll("");
        return t.split("\\r\\n|\\r|\\n", -1);
    }

    private static String clean(String line) {
        return STAMP.matcher(line.trim()).replaceFirst("").trim();
    }

    /**
     * سبب الفشل: سطر REASON اللي الـrunner بيكتبه، ولو مفيش (كود قديم أو
     * الفشل قبل ما الـrunner يشتغل) بنتعرف على أخطاء الأداة المعروفة نفسها.
     * null يعني مفيش سبب مكتوب فعلاً.
     */
    static String reason(String all) {
        String found = null;
        for (String raw : lines(all)) {
            String line = clean(raw);
            Matcher m = REASON.matcher(line);
            if (m.matches()) {
                String r = m.group(1).trim();
                if (!r.isEmpty()) found = r;   // آخر واحد: الملف المجمّع بيكرر الخطوة
                continue;
            }
            // سطر شايل العلامة بس قبله حاجة ما توقعناهاش
            int i = line.indexOf(" REASON ");
            if (i >= 0) {
                String r = line.substring(i + 8).trim();
                if (!r.isEmpty()) found = r;
            }
        }
        if (found != null) return found;
        if (all == null) return null;
        String low = all.toLowerCase(Locale.US);
        if (low.contains("no video found") || low.contains("without being logged")
                || low.contains("login required") || low.contains("empty media response"))
            return "الموقع مش بيوري الفيديو ده لغير المسجلين، فنزّله على التليفون وارفعه كملف.";
        if (low.contains("http error 429") || low.contains("too many requests"))
            return "الموقع قال استنى (429)، فوقفنا المحاولات.";
        if (low.contains("not a bot") || low.contains("sign in to confirm"))
            return "يوتيوب طلب فحص روبوت من عنوان السيرفر ده، ودي مشكلة عنوان مش لينك.";
        if (low.contains("gdrive_token_json") && low.contains("مفيش توكن"))
            return "مفيش توكن درايف في أسرار الريبو.";
        if (low.contains("timed out") || low.contains("timeout"))
            return "الموقع ما ردّش على السيرفر في الوقت المعقول، جرّب تاني بعد شوية.";
        return null;
    }

    /** لينك النتيجة من سطر العلامة (WATCH / DRIVE / GOFILE / GOFILE_DIRECT). */
    static String link(String all, String marker) {
        for (String raw : lines(all)) {
            String line = clean(raw);
            int i = line.indexOf(marker);
            if (i < 0) continue;
            // العلامة لازم تكون بداية السطر، وإلا ده صدى أمر أو نص جوّه سطر تاني.
            // وGOFILE ما تلقطش GOFILE_DIRECT لأن العلامة معاها المسافة واللينك.
            if (i != 0) continue;
            String rest = line.substring(marker.length() - "https://".length()).trim();
            int sp = rest.indexOf(' ');
            if (sp > 0) rest = rest.substring(0, sp);
            if (rest.startsWith("https://") && rest.length() > 8) return rest;
        }
        return null;
    }
}
