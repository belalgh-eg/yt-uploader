# instinct-uploader

رفع فيديو لينك إلى قناة يوتيوب من غير ما ينزل على تليفونك: GitHub بيشغّل yt-dlp على سيرفراته، وبعدها يرفع الفيديو على القناة ويرجّع لينك المشاهدة.

## من التليفون (٣ خطوات)
1. افتح الريبو في تطبيق GitHub → تبويب **Actions**.
2. من الشمال اختار **Upload video** → زر **Run workflow**.
3. الصق اللينك في خانة `video_url` (والعنوان لو عايز) → **Run workflow**. النتيجة: افتح التشغيل اللي بدأ → خطوة *Download and upload* → في آخرها سطر `WATCH https://youtube.com/watch?v=...`.

الافتراضي إن الفيديو يترفع **public**. لو عايزه خاص، خلّي `privacy` = `private`.

## الأسرار
`TOKEN_JSON` و `CLIENT_JSON` محفوظين في Settings → Secrets and variables → Actions، ومش موجودين في الكود.
