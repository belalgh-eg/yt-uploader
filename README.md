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
`TOKEN_JSON`, `CLIENT_JSON`, `GDRIVE_TOKEN_JSON`, `KEYSTORE_B64`, `KEYSTORE_PASS`, `KEYSTORE_ALIAS`, و`TRANSFER_SERVER_URL` و`TRANSFER_SERVICE_KEY` لخدمة يوتيوب المستقلة على Railway. مفيش كوكيز حساب في أي مسار.

## حالة المنصات (متحقَّق منها بالتجربة)
- فيسبوك ريلز ✅ · تيك توك ✅ · ديلي موشن ✅ · mp4 مباشر ✅ · روابط Drive ✅
- يوتيوب: الـrunner نفسه مرفوض (فحص روبوت، 3 من 3)، فاللينكات دي بتعدي على خدمة Railway المستقلة وحدها. لو الخدمة رفضت أو مش مظبوطة، التشغيل بيقول السبب في سطر REASON وما بيحاولش ينزّل يوتيوب على الـrunner.
- انستجرام وفيميو: متجرّبوش بشكل كامل.
