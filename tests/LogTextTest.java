package com.ytuploader;

/** تجربة قراءة اللوج على الكمبيوتر: javac ثم java، من غير أندرويد. */
public class LogTextTest {
    static int failed = 0;
    static void eq(String name, Object want, Object got) {
        boolean ok = want == null ? got == null : want.equals(got);
        System.out.println((ok ? "ok   " : "FAIL ") + name + (ok ? "" : "\n  want=" + want + "\n  got =" + got));
        if (!ok) failed++;
    }

    // شكل اللوج الحقيقي في أرشيف GitHub: طابع وقت لكل سطر، صدى الخطوات
    // والبيئة، أكواد ألوان، والخطوة متكررة في الملف المجمّع وملف الخطوة.
    static final String STEP =
        "2026-12-21T02:31:04.1234567Z ##[group]Run python runner.py\n"
      + "2026-12-21T02:31:04.1234567Z python runner.py\n"
      + "2026-12-21T02:31:04.1234567Z ##[endgroup]\n"
      + "2026-12-21T02:31:04.2000000Z env:\n"
      + "2026-12-21T02:31:04.2000000Z   VIDEO_URL: https://www.youtube.com/watch?v=abc\n"
      + "2026-12-21T02:31:04.2000000Z   GDRIVE_TOKEN_JSON: ***\n"
      + "2026-12-21T02:31:04.2000000Z   TOKEN_JSON: ***\n"
      + "2026-12-21T02:31:05.0000000Z [  5.0%] بينزّل من الرابط…\n"
      + "2026-12-21T02:31:09.0000000Z yt-dlp: ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for the authentication.\n"
      + "2026-12-21T02:31:09.1000000Z REASON يوتيوب طلب فحص روبوت من عنوان السيرفر ده، ودي مشكلة عنوان مش لينك.\n"
      + "2026-12-21T02:31:09.1000000Z Traceback (most recent call last):\n"
      + "2026-12-21T02:31:09.1000000Z   File \"/home/runner/work/yt-uploader/runner.py\", line 140, in <module>\n"
      + "2026-12-21T02:31:09.1000000Z     sys.exit(main())\n"
      + "2026-12-21T02:31:09.1000000Z RuntimeError: يوتيوب طلب فحص روبوت من عنوان السيرفر ده، ودي مشكلة عنوان مش لينك.\n"
      + "2026-12-21T02:31:09.2000000Z ##[error]Process completed with exit code 1.\n";

    public static void main(String[] a) {
        String today = "يوتيوب طلب فحص روبوت من عنوان السيرفر ده، ودي مشكلة عنوان مش لينك.";
        eq("سطر النهاردة لوحده", today,
           LogText.reason("REASON يوتيوب طلب فحص روبوت من عنوان السيرفر ده، ودي مشكلة عنوان مش لينك.\n"));
        eq("لوج خطوة كامل بطابع الوقت", today, LogText.reason(STEP));
        eq("الملف المجمّع وملف الخطوة مع بعض", today, LogText.reason(STEP + "\n" + STEP));
        eq("أكواد ألوان وCRLF وBOM", today,
           LogText.reason("\uFEFF2026-12-21T02:31:09.1000000Z \u001B[36;1mREASON " + today + "\u001B[0m\r\n"));
        eq("سبب الخدمة الجديد بيعدي زي ما هو", "يوتيوب بيعدي على سيرفر Railway وهو مش مظبوط لسه.",
           LogText.reason("2026-12-21T03:00:00.0000000Z REASON يوتيوب بيعدي على سيرفر Railway وهو مش مظبوط لسه.\n"));
        // صدى البيئة فيه اسم السر، وما ينفعش يتحول لسبب مخترع
        eq("مفيش سبب مكتوب", null,
           LogText.reason("2026-12-21T02:31:04Z   GDRIVE_TOKEN_JSON: ***\n2026-12-21T02:31:05Z ##[error]Process completed with exit code 1.\n"));
        eq("لوج فاضي", null, LogText.reason(""));
        eq("كود قديم من غير REASON", today,
           LogText.reason("2026-12-21T02:31:09Z ERROR: Sign in to confirm you're not a bot\n"));

        String done =
            "2026-12-21T03:10:00.0000000Z GOFILE_DIRECT https://store1.gofile.io/download/web/id/youtube-abc.mp4\n"
          + "2026-12-21T03:10:00.1000000Z GOFILE https://gofile.io/d/AbC123\n";
        eq("لينك gofile مش المباشر", "https://gofile.io/d/AbC123", LogText.link(done, "GOFILE https://"));
        eq("اللينك المباشر", "https://store1.gofile.io/download/web/id/youtube-abc.mp4",
           LogText.link(done, "GOFILE_DIRECT https://"));
        eq("لينك المشاهدة", "https://www.youtube.com/watch?v=xyz",
           LogText.link("2026-12-21T03:10:00Z WATCH https://www.youtube.com/watch?v=xyz\n", "WATCH https://"));
        eq("صدى اللينك في البيئة مش نتيجة", null,
           LogText.link("2026-12-21T02:31:04Z   VIDEO_URL: https://www.youtube.com/watch?v=abc\n", "WATCH https://"));
        System.out.println(failed == 0 ? "كل التجارب عدّت" : failed + " تجربة وقعت");
        if (failed > 0) System.exit(1);
    }
}
