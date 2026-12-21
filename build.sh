#!/usr/bin/env bash
# Builds and signs a debug APK with the Android SDK (no Gradle).
set -euo pipefail
: "${ANDROID_HOME:?set ANDROID_HOME}"
BT="$ANDROID_HOME/build-tools/34.0.0"
PLAT="$ANDROID_HOME/platforms/android-34/android.jar"
OUT="${1:-instinct-uploader.apk}"
rm -rf build && mkdir -p build/gen build/classes build/dex
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -o build/base.apk -I "$PLAT" --manifest AndroidManifest.xml -R build/res.zip \
  --java build/gen --min-sdk-version 24 --target-sdk-version 34 --auto-add-overlay -A assets
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$PLAT" -classpath "$PLAT" \
  -d build/classes build/gen/com/ytuploader/R.java src/com/ytuploader/*.java
"$BT/d8" --lib "$PLAT" --min-api 24 --output build/dex $(find build/classes -name '*.class')
(cd build/dex && zip -q -X ../base.apk classes.dex)
"$BT/zipalign" -f 4 build/base.apk build/aligned.apk
KS="${KEYSTORE:-release.keystore}"
KS_PASS="${KEYSTORE_PASS:-}"   # لازم تتحدد من البيئة أو من GitHub secret
KS_ALIAS="${KEYSTORE_ALIAS:-ytuploader}"
if [ -n "${KEYSTORE_B64:-}" ]; then
  echo "$KEYSTORE_B64" | base64 -d > build/release.keystore
  KS=build/release.keystore
fi
if [ ! -f "$KS" ]; then
  echo "missing keystore $KS - refusing to build with a throwaway key" >&2
  exit 1
fi
"$BT/apksigner" sign --ks "$KS" --ks-pass "pass:$KS_PASS" --ks-key-alias "$KS_ALIAS" \
  --key-pass "pass:$KS_PASS" --out "$OUT" build/aligned.apk
"$BT/apksigner" verify --print-certs "$OUT" | head -3
ls -l "$OUT"
