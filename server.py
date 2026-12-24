#!/usr/bin/env python3
"""Small web service: paste a link, the server downloads it and uploads it to YouTube.

One page, one link field. Download + upload happen on the server, so the
phone's connection carries nothing.

Env:
  PORT          port to listen on (default 8080)
  APP_KEY       optional shared key; if set, the page requires ?k=APP_KEY
  CLIENT_JSON   OAuth client json (string) - defaults to ./client_secret.json
  TOKEN_JSON    OAuth token json (string)  - defaults to ./token.json
  YTDLP         optional path to a yt-dlp binary for social links
"""
import json, os, re, shutil, subprocess, tempfile, threading, time, urllib.parse, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, 'token.json')
CLIENT_FILE = os.path.join(HERE, 'client_secret.json')
SCOPES = ['https://www.googleapis.com/auth/youtube.upload',
          'https://www.googleapis.com/auth/youtube']
JOBS = {}
LOCK = threading.Lock()
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'


def _retry_after_seconds(headers):
    """Retry-After as seconds (int form or HTTP-date). None when absent/invalid."""
    raw = (headers or {}).get('Retry-After')
    if not raw:
        return None
    raw = str(raw).strip()
    try:
        v = int(raw)
        return v if v >= 0 else None
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        import datetime
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        delta = (dt - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        return max(0, int(delta))
    except Exception:
        return None


def _nice_name(url):
    """Readable file name for the uploaded file: platform + id, or a timestamp."""
    import datetime, re as _re
    host = (url.split('/')[2] if '://' in url else '').lower()
    platform = ('facebook' if 'facebook' in host or 'fb.watch' in host else
                'tiktok' if 'tiktok' in host else
                'youtube' if 'youtu' in host else
                'instagram' if 'instagram' in host else
                'dailymotion' if 'dailymotion' in host else
                'vimeo' if 'vimeo' in host else
                'drive' if 'drive.google' in host else 'video')
    ids = _re.findall(r'(?:reel|video|shorts|live|v|d|youtu\.be)/([A-Za-z0-9_-]{6,})', url)
    vid = ids[-1] if ids else ''
    if not vid:
        m = _re.search(r'[?&]v=([A-Za-z0-9_-]{6,})', url)
        vid = m.group(1) if m else ''
    if not vid:
        ids = _re.findall(r'([0-9]{8,})', url)
        vid = ids[-1] if ids else ''
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M')
    return f"{platform}-{vid}" if vid else f"{platform}-{stamp}"


def _rename_for_upload(path, url):
    base = _nice_name(url)
    ext = os.path.splitext(path)[1] or '.mp4'
    new = os.path.join(os.path.dirname(path), base + ext)
    try:
        if os.path.abspath(new) != os.path.abspath(path):
            if os.path.exists(new):
                os.remove(new)
            os.replace(path, new)
        return new
    except Exception:
        return path


def _rate_limited(url, headers):
    wait = _retry_after_seconds(headers)
    where = url.split('/')[2] if '://' in url else url
    if wait is None:
        return RuntimeError(f'{where} حَدّ الطلبات (429) من غير ما يقول استنى قد إيه. '
                            f'مش هنعيد المحاولة على طول عشان ما نطوّلش العقاب — جرّب بعد شوية.')
    mins, secs = divmod(wait, 60)
    human = (f'{mins} دقيقة' + (f' و{secs} ثانية' if secs else '')) if mins else f'{secs} ثانية'
    return RuntimeError(f'{where} حَدّ الطلبات (429) وقال استنى {human}. '
                        f'مش هنبعت طلبات تانية للموقع ده قبل كده.')


# ---------- oauth ----------
def _client():
    raw = os.environ.get('CLIENT_JSON')
    d = json.loads(raw) if raw else json.load(open(CLIENT_FILE))
    d = d.get('installed') or d.get('web') or d
    return d['client_id'], d['client_secret']


def _token():
    raw = os.environ.get('TOKEN_JSON')
    if raw:
        return json.loads(raw)
    if os.path.exists(TOKEN_FILE):
        return json.load(open(TOKEN_FILE))
    raise RuntimeError('No OAuth token configured (TOKEN_JSON).')


def access_token():
    tok = _token()
    if tok.get('expires_at', 0) > time.time():
        return tok['access_token']
    cid, csec = _client()
    r = requests.post('https://oauth2.googleapis.com/token', data={
        'client_id': cid, 'client_secret': csec, 'grant_type': 'refresh_token',
        'refresh_token': tok['refresh_token']}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError('Token refresh failed: ' + r.text[:300])
    d = r.json()
    tok['access_token'] = d['access_token']
    tok['expires_at'] = time.time() + d.get('expires_in', 3600) - 60
    if not os.environ.get('TOKEN_JSON'):
        json.dump(tok, open(TOKEN_FILE, 'w'))
    return tok['access_token']


# ---------- download ----------
def _gofile_direct(url):
    """gofile share links need a premium API token to resolve; refuse clearly."""
    return None


_YOUTUBE_HOSTS = ('youtube.com', 'youtu.be', 'youtube-nocookie.com')


def is_youtube_url(url):
    """True only for a real YouTube host (or a subdomain of one).

    Host comparison, not substring search: youtube.com.evil.com and
    evil.com/?u=youtube.com are not YouTube, while www./m./music. are.
    """
    try:
        u = urllib.parse.urlparse((url or '').strip())
        host = (u.hostname or '').lower().rstrip('.')
    except ValueError:
        return False
    if u.scheme not in ('http', 'https') or not host:
        return False
    return any(host == h or host.endswith('.' + h) for h in _YOUTUBE_HOSTS)


def _youtube_via_service(url, dest_dir, progress):
    """Download a YouTube link through the standalone Railway service.

    YouTube bot-checks GitHub runner addresses, so the runner never
    downloads YouTube itself and never falls back to doing so: a refusal
    from the service is the answer, in the service's own sentence. No
    cookies anywhere in this path.
    """
    base = (os.environ.get('TRANSFER_SERVER_URL') or '').strip().rstrip('/')
    key = (os.environ.get('TRANSFER_SERVICE_KEY') or '').strip()
    if not base or not key:
        raise RuntimeError('يوتيوب بيعدي على سيرفر Railway وهو مش مظبوط لسه.')
    progress(5, 'بينزّل من الرابط…')
    unreachable = RuntimeError('ما قدرناش نوصل لسيرفر Railway اللي بينزّل يوتيوب.')
    try:
        # قراءة طويلة عن قصد: الخدمة بتنزّل الفيديو الأول وبعدين تبعته،
        # فأول بايت ممكن يتأخر دقايق. المهلة دي بين البايتات مش للكل.
        r = requests.post(base + '/api/service/youtube',
                          headers={'X-Service-Key': key},
                          json={'url': url, 'quality': 1080},
                          stream=True, timeout=(15, 1200))
    except requests.RequestException:
        raise unreachable
    with r:
        if r.status_code != 200:
            sentence = ''
            try:
                sentence = str((r.json() or {}).get('error') or '').strip()
            except Exception:
                sentence = ''
            sentence = ' '.join(sentence.split())[:300]
            # جملة الخدمة زي ما هي مهما كان الـcode، حتى لو مش معروف لينا
            raise RuntimeError(sentence or
                               'سيرفر Railway رفض تنزيل يوتيوب من غير سبب مكتوب.')
        name = urllib.parse.unquote(r.headers.get('X-Filename') or '')
        ext = os.path.splitext(os.path.basename(name))[1].lower()
        if ext not in ('.mp4', '.mov', '.m4v', '.webm', '.mkv'):
            ext = '.mp4'
        title = urllib.parse.unquote(r.headers.get('X-Video-Title') or '').strip()
        if title:
            print('TITLE', ' '.join(title.split())[:200], flush=True)
        out = os.path.join(dest_dir, 'source' + ext)
        total = int(r.headers.get('Content-Length') or 0)
        got = 0
        try:
            with open(out, 'wb') as f:
                for chunk in r.iter_content(1 << 20):
                    if not chunk:
                        continue
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        progress(10 + 45 * got / total, f'بينزّل: {got/1e6:.0f} ميجا')
        except requests.RequestException:
            if os.path.exists(out):
                os.remove(out)
            raise unreachable
    if not got or (total and got != total):
        if os.path.exists(out):
            os.remove(out)
        raise RuntimeError('الملف اللي رجع من سيرفر Railway ناقص.')
    return out


def resolve_and_download(url, dest_dir, progress):
    """Return path of a local media file for this url."""
    url = url.strip()
    if is_youtube_url(url):
        return _rename_for_upload(_youtube_via_service(url, dest_dir, progress), url)
    m = re.match(r'https?://(?:www\.)?gofile\.io/d/([A-Za-z0-9]+)', url)
    if m:
        raise RuntimeError(
            'روابط gofile محتاجة حساب premium عشان السيرفر ينزّلها. '
            'ابعت رابط مباشر للملف أو رابط Google Drive عام.')
    m = re.search(r'drive\.google\.com/(?:file/d/|open\?id=|uc\?id=)([A-Za-z0-9_-]{10,})', url)
    if m:
        return _drive_download(m.group(1), dest_dir, progress)
    ytdlp = os.environ.get('YTDLP') or shutil.which('yt-dlp')
    if ytdlp and not re.search(r'\.(mp4|mov|m4v|webm|mkv)(\?|$)', url, re.I):
        return _rename_for_upload(_ytdlp(ytdlp, url, dest_dir, progress), url)
    return _rename_for_upload(_http_download(url, dest_dir, progress), url)


def _drive_download(fid, dest_dir, progress):
    out = os.path.join(dest_dir, 'source.mp4')
    base = 'https://drive.usercontent.google.com/download'
    with requests.get(base, params={'id': fid, 'export': 'download', 'confirm': 't'},
                      stream=True, timeout=120, headers={'User-Agent': UA}) as r:
        r.raise_for_status()
        total = int(r.headers.get('Content-Length') or 0)
        got = 0
        with open(out, 'wb') as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if total:
                    progress(10 + 50 * got / total, f'بينزّل من Drive: {got/1e6:.0f} ميجا')
    return out


# نفس قواعد تطبيق النقل (1.7.0): الأداة ما تعيدش بنفسها لأنها ما بتفرّقش
# بين عطل عابر وبين 429 أو فحص روبوت، وإحنا بنعيد العابر بس.
_TRANSIENT = re.compile(r'timed out|timeout|unable to download webpage|connection|network|'
                        r'temporary failure|eof occurred|http error 5\d\d|service unavailable', re.I)
_RATE = re.compile(r'http error 429|too many requests|rate.?limit', re.I)
_BOT = re.compile(r"sign in to confirm|not a bot|bot check|confirm you.?re not a bot", re.I)
# فيسبوك وإنستجرام ما بيورّوش فيديوهات كتير لغير المسجلين. لينك /share/ نفسه
# بيتحل عادي والمستخرج بيوصل لرقم الفيديو، وبعدين الصفحة بترجع من غير فيديو.
_NOVIDEO = re.compile(r'no video found|accessible in your browser without being logged|'
                      r'login required|you must log in|log in to (see|view|continue)|'
                      r'empty media response|requested content is not available', re.I)

def _ytdlp_error(err):
    # الرسالة جملة واحدة نضيفة لأن التطبيق بيعرضها زي ما هي، وتفاصيل الأداة
    # بتتطبع لوحدها في اللوج.
    if _RATE.search(err or ''):
        return RuntimeError('الموقع قال استنى (429)، فوقفنا المحاولات.'), False
    if _BOT.search(err or ''):
        # يوتيوب ما بيعديش هنا أصلاً (Railway)، فالجملة عن الموقع عموماً
        return RuntimeError('الموقع طلب فحص روبوت من عنوان السيرفر ده، ودي مشكلة عنوان مش لينك.'), False
    if _NOVIDEO.search(err or ''):
        return RuntimeError('الموقع مش بيوري الفيديو ده لغير المسجلين، فنزّله على التليفون وارفعه كملف.'), False
    if _TRANSIENT.search(err or ''):
        return RuntimeError('الموقع ما ردّش على السيرفر في الوقت المعقول، جرّب تاني بعد شوية.'), True
    if re.search(r'private video|members-only|age|403|forbidden|unavailable|removed|404|unsupported url', err or '', re.I):
        return RuntimeError('الموقع رفض اللينك أو الفيديو مش متاح.'), False
    return RuntimeError('التنزيل فشل والسبب مش واضح من رد الموقع.'), False

def _ytdlp(binary, url, dest_dir, progress):
    progress(5, 'بينزّل من الرابط…')
    out = os.path.join(dest_dir, 'source.%(ext)s')
    extra = []
    node = shutil.which('node')
    if node:
        extra = ['--js-runtimes', 'node:' + node]
    # مفيش كوكيز حساب في أي مسار: يوتيوب بيعدي على خدمة Railway، والباقي
    # بينزل زي ما هو متاح لغير المسجلين.
    # أعلى جودة من غير سقف: أحسن فيديو + أحسن صوت وندمجهم mp4. السقف 1080
    # اللي كان هنا كان بينزّل نسخة أوطى لما الموقع يعرض أعلى من كده (زي فيسبوك
    # اللي بيدي 4K أو ريلز 1080×1920). الدمج محتاج ffmpeg، ولو مش موجود
    # بينزل أحسن ملف مجهّز (صوته معاه) بدل ما يفشل.
    if shutil.which('ffmpeg'):
        fmt = 'bv*+ba/b'
        merge = ['--merge-output-format', 'mp4']
    else:
        fmt = 'b'
        merge = []
    cmd = [binary, '--no-config', '--no-plugin-dirs', '-f', fmt] + merge + [
           '-o', out, '--no-playlist',
           '--socket-timeout', '60', '--retries', '0', '--extractor-retries', '0',
           '--sleep-requests', '1'] + extra + ['--', url]
    for attempt in range(3):
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        if p.returncode == 0:
            break
        # ملفات نص نزلة من محاولة عابرة ما تتلزقش في اللي بعدها
        for f in os.listdir(dest_dir):
            if f.startswith('source.'):
                os.remove(os.path.join(dest_dir, f))
        raw = p.stderr or p.stdout or ''
        print('yt-dlp:', ' | '.join(raw.strip().splitlines()[-2:])[:400], flush=True)
        error, transient = _ytdlp_error(raw)
        if not transient or attempt == 2:
            raise error
        time.sleep(2 * (attempt + 1))
    for f in os.listdir(dest_dir):
        if f.startswith('source.'):
            path = os.path.join(dest_dir, f)
            progress(50, 'نزل: ' + _describe_media(path))
            return path
    raise RuntimeError('التنزيل خلص من غير ملف.')


def _describe_media(path):
    """WxH and size of the downloaded file, so the run log shows the real quality."""
    size = os.path.getsize(path) / 1e6
    text = f'{size:.0f} ميجا'
    probe = shutil.which('ffprobe')
    if probe:
        try:
            r = subprocess.run([probe, '-v', 'error', '-select_streams', 'v:0',
                                '-show_entries', 'stream=width,height',
                                '-of', 'csv=p=0:s=x', path],
                               capture_output=True, text=True, timeout=60)
            dims = (r.stdout or '').strip().splitlines()[0].strip()
            if dims and 'x' in dims:
                text = f'{dims} · {text}'
        except Exception:
            pass
    return text

def _http_download(url, dest_dir, progress):
    out = os.path.join(dest_dir, 'source.mp4')
    with requests.get(url, stream=True, timeout=120, headers={'User-Agent': UA}) as r:
        if r.status_code == 429:
            raise _rate_limited(url, r.headers)
        r.raise_for_status()
        ctype = r.headers.get('Content-Type', '')
        if 'text/html' in ctype:
            raise RuntimeError('الرابط ده صفحة مش ملف. ابعت رابط ملف مباشر أو Google Drive عام.')
        total = int(r.headers.get('Content-Length') or 0)
        got = 0
        with open(out, 'wb') as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if total:
                    progress(10 + 50 * got / total, f'بينزّل: {got/1e6:.0f} ميجا')
    return out


# ---------- upload ----------
def youtube_upload(path, title, description, tags, publish, progress):
    size = os.path.getsize(path)
    meta = {'snippet': {'title': title[:100], 'description': description[:4900],
                        'tags': tags[:30], 'categoryId': '1'},
            'status': {'privacyStatus': 'public' if publish else 'private',
                       'selfDeclaredMadeForKids': False}}
    tok = access_token()
    r = requests.post(
        'https://www.googleapis.com/upload/youtube/v3/videos'
        '?uploadType=resumable&part=snippet,status',
        headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json',
                 'X-Upload-Content-Length': str(size),
                 'X-Upload-Content-Type': 'video/mp4'},
        data=json.dumps(meta), timeout=60)
    if r.status_code >= 300:
        raise RuntimeError('فشل بدء الرفع: ' + r.text[:300])
    session = r.headers['Location']
    chunk = 8 << 20
    sent = 0
    vid = None
    with open(path, 'rb') as f:
        while sent < size:
            data = f.read(chunk)
            headers = {'Content-Length': str(len(data)),
                       'Content-Range': f'bytes {sent}-{sent+len(data)-1}/{size}'}
            rr = requests.put(session, headers=headers, data=data, timeout=600)
            if rr.status_code in (200, 201):
                vid = rr.json().get('id')
                break
            if rr.status_code == 308:
                rng = rr.headers.get('Range')
                sent = int(rng.split('-')[-1]) + 1 if rng else sent + len(data)
                progress(60 + 38 * sent / size, f'بيرفع: {sent/1e6:.0f} من {size/1e6:.0f} ميجا')
                continue
            raise RuntimeError(f'الرفع اتوقف ({rr.status_code}): ' + rr.text[:300])
    if not vid:
        raise RuntimeError('الرفع خلص من غير معرّف فيديو.')
    return 'https://www.youtube.com/watch?v=' + vid


# ---------- jobs ----------
def run_job(job_id, link, title, desc, tags, publish):
    job = JOBS[job_id]

    def progress(pct, msg):
        job['pct'] = round(pct, 1)
        job['message'] = msg

    tmp = tempfile.mkdtemp(prefix='job-')
    try:
        progress(3, 'بدأت')
        path = resolve_and_download(link, tmp, progress)
        progress(60, 'خلص التنزيل، بيبدأ الرفع')
        url = youtube_upload(path, title, desc, tags, publish, progress)
        job.update(stage='done', pct=100, message='تم', url=url)
    except Exception as e:  # noqa: BLE001
        job.update(stage='error', message=str(e)[:600])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def new_job(link, title, desc, tags, publish):
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {'stage': 'running', 'pct': 0, 'message': 'في الطابور', 'url': None,
                    'title': title}
    threading.Thread(target=run_job, args=(job_id, link, title, desc, tags, publish),
                     daemon=True).start()
    return job_id


# ---------- http ----------
PAGE = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>رفع فيديو</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#0f1115;color:#e8e8ea}
main{max-width:560px;margin:0 auto;padding:24px 18px 60px}
h1{font-size:20px;margin:18px 0 6px}
p.hint{color:#9aa0aa;font-size:13px;margin:0 0 20px}
label{display:block;font-size:13px;color:#9aa0aa;margin:14px 0 6px}
input[type=text],textarea{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;
border:1px solid #2a2f3a;background:#171a21;color:#e8e8ea;font-size:15px}
textarea{min-height:90px}
.row{display:flex;align-items:center;gap:8px;margin:16px 0}
button{width:100%;padding:14px;border:0;border-radius:10px;background:#3b6ef6;color:#fff;
font-size:16px;font-weight:600}
button:disabled{opacity:.5}
#status{margin-top:18px;font-size:14px;color:#c7cbd4;white-space:pre-wrap}
.bar{height:8px;background:#222833;border-radius:6px;overflow:hidden;margin-top:10px}
.bar>i{display:block;height:100%;width:0;background:#3b6ef6;transition:width .4s}
a.out{color:#7aa2ff;word-break:break-all}
</style></head><body><main>
<h1>ارفع فيديو على القناة</h1>
<p class="hint">حط اللينك، والسيرفر ينزّل ويرفع. نت تليفونك مش بيتحمل حاجة.</p>
<form id="f">
<label>لينك الفيديو</label>
<input type="text" name="link" placeholder="https://drive.google.com/file/d/..." required>
<label>العنوان</label>
<input type="text" name="title" placeholder="GOJO vs EVERYONE - Anime AI Edit" required>
<label>الوصف (اختياري)</label>
<textarea name="desc"></textarea>
<label>تاجات (بفاصلة)</label>
<input type="text" name="tags" placeholder="anime, ai, edit">
<div class="row"><input type="checkbox" name="publish" id="p"><label for="p" style="margin:0">انشر على طول (public)</label></div>
<button id="go">ارفع</button>
</form>
<div id="status"></div>
<div class="bar"><i id="p"></i></div>
<script>
const f=document.getElementById('f'),st=document.getElementById('status'),go=document.getElementById('go'),bar=document.getElementById('p');
f.addEventListener('submit',async e=>{
 e.preventDefault();go.disabled=true;st.textContent='بيبدأ…';
 const body=new URLSearchParams(new FormData(f));
 const r=await fetch('submit'+location.search,{method:'POST',body});
 const j=await r.json();
 if(j.error){st.textContent=j.error;go.disabled=false;return}
 const poll=setInterval(async()=>{
   const s=await (await fetch('job/'+j.id+'.json'+location.search)).json();
   st.innerHTML=s.message+(s.url?'\\n<a class="out" href="'+s.url+'" target="_blank">'+s.url+'</a>':'');
   bar.style.width=(s.pct||0)+'%';
   if(s.stage==='done'||s.stage==='error'){clearInterval(poll);go.disabled=false;}
 },1500);
});
</script></main></body></html>"""


class H(BaseHTTPRequestHandler):
    server_version = 'ytuploader'

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        raw = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _key_ok(self, q):
        want = os.environ.get('APP_KEY')
        return not want or q.get('k', [''])[0] == want

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == '/healthz':
            return self._send(200, json.dumps({'ok': True}))
        if not self._key_ok(q):
            return self._send(403, json.dumps({'error': 'forbidden'}))
        if u.path in ('/', '/index.html'):
            return self._send(200, PAGE, 'text/html; charset=utf-8')
        m = re.match(r'^/job/([0-9a-f]+)\.json$', u.path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._send(404, json.dumps({'error': 'not found'}))
            return self._send(200, json.dumps(job))
        return self._send(404, json.dumps({'error': 'not found'}))

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path != '/submit':
            return self._send(404, json.dumps({'error': 'not found'}))
        if not self._key_ok(q):
            return self._send(403, json.dumps({'error': 'forbidden'}))
        n = int(self.headers.get('Content-Length') or 0)
        form = urllib.parse.parse_qs(self.rfile.read(n).decode('utf-8'))
        g = lambda k, d='': (form.get(k) or [d])[0]
        link, title = g('link').strip(), g('title').strip()
        if not link or not title:
            return self._send(400, json.dumps({'error': 'لينك وعنوان مطلوبين'}))
        tags = [t.strip() for t in g('tags').split(',') if t.strip()]
        running = [j for j in JOBS.values() if j['stage'] == 'running']
        if len(running) >= 2:
            return self._send(429, json.dumps({'error': 'فيه رفع شغال دلوقتي، استنى يخلص'}))
        job_id = new_job(link, title, g('desc'), tags, bool(g('publish')))
        return self._send(200, json.dumps({'id': job_id}))


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '8080'))
    print(f'listening on {port}', flush=True)
    ThreadingHTTPServer(('0.0.0.0', port), H).serve_forever()
