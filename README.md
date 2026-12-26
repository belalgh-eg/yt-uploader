# YT Uploader — السورس الكامل

تطبيق أندرويد صغير (package `com.ytuploader`) + GitHub Actions، بيعمل حاجتين:
1. ياخد لينك فيديو، ينزّله على سيرفر GitHub، ويرفعه على **يوتيوب** أو **gofile** أو **Google Drive**، ويرجّع اللينك.
2. يرفع ملف من التليفون على **gofile** مباشرة.

## الملفات
- `src/com/ytuploader/MainActivity.java` — التطبيق كله (شاشة واحدة، من غير أي مكتبات خارجية)، و`LogText.java` قراءة لوج التشغيل لوحدها عشان تتجرّب على الكمبيوتر (`tests/LogTextTest.java`).
- `res/values/strings.xml` + `AndroidManifest.xml` — الاسم والصلاحيات (`INTERNET` بس) والإصدار.
- `build.sh` — بناء APK من غير Gradle: aapt2 → javac → d8 → zipalign → apksigner.
- `assets/` + `patch-manifest.json` + `CHANGELOG.md` — تاريخ الإصدارات جوه التطبيق نفسه.
- `.github/workflows/upload.yml` — الـworkflow اللي بينزّل ويرفع (يوتيوب / gofile / درايف).
- `botkeep-service/` — خدمة استخراج يوتيوب المستقلة اللي بتتنشر على Botkeep، باختباراتها وشرح نشرها.
- `.github/workflows/build-apk.yml` — بيبني الـAPK على GitHub ويطلّعه artifact.
- `server.py` / `runner.py` — منطق التنزيل والرفع اللي الـworkflow بيشغّله.

## البناء
```
export JAVA_HOME=<jdk17>
export ANDROID_HOME=<android-sdk بbuild-tools 34 وplatform 34>
export KEYSTORE=/path/release.keystore KEYSTORE_PASS=<...> KEYSTORE_ALIAS=<...>
bash build.sh yt-uploader.apk
```
البناء بيفشل عن قصد لو مفيش keystore — عشان مايتعملش مفتاح جديد كل مرة (ده كان بيخلي التحديث يفشل).

## الأسرار المطلوبة (مش موجودة في الملف ده)
في Settings → Secrets and variables → Actions:
`TOKEN_JSON`, `CLIENT_JSON`, `GDRIVE_TOKEN_JSON`, `KEYSTORE_B64`, `KEYSTORE_PASS`, `KEYSTORE_ALIAS`، ولتنزيل يوتيوب `TRANSFER_SERVER_URL` (عنوان خدمة Botkeep) و`TRANSFER_SERVICE_KEY` (نفس مفتاح الخدمة). مفيش كوكيز حساب في أي مسار. ولتنزيل gofile فيه متغيرين اختياريين (Variables مش أسرار): `GOFILE_WT_SALT` لو ملح هيدر الموقع اتبدل، و`GOFILE_MAX_FILE_BYTES` لسقف حجم كل ملف (الافتراضي 2 جيجا).

## حالة المنصات (متحقَّق منها بالتجربة)
- فيسبوك ريلز ✅ · تيك توك ✅ · ديلي موشن ✅ · mp4 مباشر ✅ · روابط Drive ✅
- يوتيوب كمصدر: رجع بقرار بلال في 2026-12-25. التنزيل على سيرفر Botkeep المجاني عبر خدمة الاستخراج في `botkeep-service/` (مهمة غير متزامنة، جودة 720 بتنزل درجة لو الحجم عدى 300 ميجا، مهمة واحدة في المرة)، والرانر يسحب الملف ويرفعه على Google Drive. الرانر نفسه ما بينزّلش يوتيوب أبدًا، ولو الخدمة رفضت أو عنوانها ومفتاحها مش محطوطين بيقف ويقول السبب. الحساب والعرض جاهزين لحد 2027-03-25، بس لسه ما اتنشرش ولا اتجرب حي. يوتيوب كوجهة رفع زي ما هو لباقي المصادر.
- gofile كمصدر (1.18): لينك `gofile.io/d/<code>` بينزل على الرانر بحساب ضيف وهيدر موقع زي تطبيق الويب الرسمي، وكل ملفات الفولدر (والفولدرات الفرعية مفردة باسم الفولدر الفرعي قبل اسم الملف) بتترفع واحد واحد في مجلد YT Uploader على Google Drive، والوجهة بتتثبت على Drive زي يوتيوب. لسه ما اتجربش تنزيل حي بالملح الحالي؛ لو gofile رد `error-notPremium` يبقى الملح اتبدل ويتحط الجديد في `GOFILE_WT_SALT`.
- انستجرام وفيميو: متجرّبوش بشكل كامل.
