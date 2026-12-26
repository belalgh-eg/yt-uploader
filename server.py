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
  GOFILE_WT_SALT          optional override for gofile's rotating website-token salt
  GOFILE_MAX_FILE_BYTES   optional per-file size cap for gofile downloads
"""
import hashlib, json, os, re, shutil, subprocess, tempfile, threading, time, urllib.parse, uuid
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
# gofile كمصدر: الـAPI الرسمي بقى Premium للطلبات العادية، لكن تطبيق
# الويب الرسمي بيشتغل بحساب ضيف (POST /accounts) وهيدر X-Website-Token
# محسوب sha256 من الـUser-Agent واللغة (X-BL) وتوكن الضيف وفترة زمنية
# أربع ساعات وملح بيتبدل من وقت للتاني. الملح اللي تحت مستخرج حيًا
# 2026-12-26 من https://gofile.io/js/wt.obf.js، ولو اتبدل وبدأ الرد
# يرجع error-notPremium يبقى الملح الجديد يتحط في GOFILE_WT_SALT من
# غير دفع كود. تنزيل الملف نفسه محتاج كوكي accountToken بتوكن الضيف.
# لسه ما اتجربش تنزيل حي بالملح ده (إعادة الفحص وقعت timeout شبكة).
GOFILE_API = 'https://api.gofile.io'
GOFILE_WT_SALT_DEFAULT = '12af056dacea0b'
GOFILE_LANG = 'en-US'
# سقف حجم كل ملف لوحده قبل ما ينزل، وبيتغير من GOFILE_MAX_FILE_BYTES.
GOFILE_MAX_FILE_BYTES_DEFAULT = 2_000_000_000
_GOFILE_TRANSIENT = 'الموقع ما ردّش على السيرفر في الوقت المعقول، جرّب تاني بعد شوية.'


def _human_size(n):
    """حجم بشري بالميجا أو الجيجا، عمره ما يطلع بايت خام."""
    n = max(0, int(n or 0))
    if n >= 1_000_000_000:
        return f'{n / 1e9:.1f} جيجا'
    if n >= 10_000_000:
        return f'{n / 1e6:.0f} ميجا'
    text = f'{n / 1e6:.3f}'.rstrip('0').rstrip('.')
    return f'{text} ميجا'


def _gofile_code(url):
    """Share code of a gofile.io/d/<code> link, else None. Host-checked."""
    try:
        u = urllib.parse.urlparse((url or '').strip())
        host = (u.hostname or '').lower().rstrip('.')
    except ValueError:
        return None
    if u.scheme not in ('http', 'https'):
        return None
    if host != 'gofile.io' and not host.endswith('.gofile.io'):
        return None
    m = re.fullmatch(r'/d/([A-Za-z0-9]+)/?', u.path or '')
    return m.group(1) if m else None


def is_gofile_url(url):
    return _gofile_code(url) is not None


def _gofile_website_token(token):
    salt = (os.environ.get('GOFILE_WT_SALT') or '').strip() or GOFILE_WT_SALT_DEFAULT
    bucket = int(time.time() // 14400)
    raw = f'{UA}::{GOFILE_LANG}::{token}::{bucket}::{salt}'
    return hashlib.sha256(raw.encode()).hexdigest()


def _gofile_max_bytes():
    try:
        value = int((os.environ.get('GOFILE_MAX_FILE_BYTES') or '').strip())
    except ValueError:
        value = 0
    return value if value > 0 else GOFILE_MAX_FILE_BYTES_DEFAULT


def _gofile_refusal(payload, http_status):
    """سبب الرفض الحقيقي: status بتاع gofile زي ما رجع."""
    status = (payload or {}).get('status') if isinstance(payload, dict) else None
    return RuntimeError(f'gofile رفض ({status or http_status}).')


def _gofile_json(resp):
    try:
        payload = resp.json()
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _gofile_guest_token():
    try:
        r = requests.post(GOFILE_API + '/accounts',
                          headers={'User-Agent': UA, 'X-BL': GOFILE_LANG},
                          timeout=60)
    except requests.RequestException:
        raise RuntimeError(_GOFILE_TRANSIENT)
    payload = _gofile_json(r)
    token = ((payload or {}).get('data') or {}).get('token')
    if r.status_code != 200 or (payload or {}).get('status') != 'ok' or not token:
        raise _gofile_refusal(payload, r.status_code)
    return token


def _gofile_children(content_id, token):
    """كل أبناء فولدر واحد، بتصفح page/pageSize لحد ما hasNextPage يقف."""
    headers = {'User-Agent': UA, 'X-BL': GOFILE_LANG,
               'X-Website-Token': _gofile_website_token(token),
               'Authorization': 'Bearer ' + token}
    children = {}
    page = 1
    while page <= 1000:
        try:
            r = requests.get(f'{GOFILE_API}/contents/{content_id}',
                             params={'page': page, 'pageSize': 100},
                             headers=headers, timeout=60)
        except requests.RequestException:
            raise RuntimeError(_GOFILE_TRANSIENT)
        payload = _gofile_json(r)
        if r.status_code != 200 or (payload or {}).get('status') != 'ok':
            raise _gofile_refusal(payload, r.status_code)
        data = payload.get('data') or {}
        page_children = data.get('children')
        if isinstance(page_children, dict):
            children.update(page_children)
        elif data.get('link'):
            # محتوى ملف واحد من غير children: هو نفسه الملف
            children[data.get('id') or content_id] = data
        metadata = payload.get('metadata') or data.get('metadata') or {}
        if not metadata.get('hasNextPage'):
            break
        page += 1
    return children


def _gofile_safe_name(name, fallback):
    name = re.sub(r'[\x00-\x1f/\\]+', '-', str(name or '')).strip().strip('.')
    if not name:
        name = fallback
    if len(name) > 180:
        stem, ext = os.path.splitext(name)
        name = stem[:180 - len(ext)] + ext
    return name


def _gofile_collect(content_id, token, prefix, out, seen_folders, depth=0):
    """يفرد الفولدرات الفرعية: اسم الملف بيسبقه اسم فولدره الفرعي
    (وكل مستوى أعمق بيضيف اسمه) عشان ملفين بنفس الاسم في فولدرين
    مختلفين ما يتصادموش، وكلهم بيترفعوا في مجلد YT Uploader نفسه."""
    if depth > 20:
        return
    for child_id, child in _gofile_children(content_id, token).items():
        if not isinstance(child, dict):
            continue
        name = _gofile_safe_name(child.get('name'), str(child_id))
        if child.get('link') or child.get('type') == 'file':
            try:
                size = int(child.get('size') or 0)
            except (TypeError, ValueError):
                size = 0
            out.append({'name': prefix + name, 'size': size,
                        'link': child.get('link'),
                        'mimetype': child.get('mimetype') or ''})
        else:
            folder_id = child.get('id') or child_id
            if folder_id in seen_folders:
                continue
            seen_folders.add(folder_id)
            _gofile_collect(folder_id, token, f'{prefix}{name} - ',
                            out, seen_folders, depth + 1)


def _gofile_download(code, dest_dir, progress):
    """نزّل كل ملفات لينك gofile بأسمائها، وارجع بقائمة المسارات."""
    progress(5, 'بينزّل من الرابط…')
    token = _gofile_guest_token()
    files = []
    _gofile_collect(code, token, '', files, {code})
    if not files:
        raise RuntimeError('gofile رفض: مفيش ملفات في اللينك ده.')
    cap = _gofile_max_bytes()
    # الرفض بالحجم قبل تنزيل أي ملف، مش بعد ما نصهم ينزل
    for f in files:
        if f['size'] > cap:
            raise RuntimeError(
                f"gofile رفض: {f['name']} حجمه {_human_size(f['size'])} "
                f"وده أكبر من السقف {_human_size(cap)}.")
    total = sum(f['size'] for f in files)
    done = 0
    paths = []
    used = set()
    for f in files:
        name = _gofile_safe_name(f['name'], 'file')
        stem, ext = os.path.splitext(name)
        candidate, n = name, 2
        while candidate in used or os.path.exists(os.path.join(dest_dir, candidate)):
            candidate = f'{stem} ({n}){ext}'
            n += 1
        used.add(candidate)
        out = os.path.join(dest_dir, candidate)
        if not f['link']:
            raise RuntimeError(f"gofile رفض: {name} مالوش لينك تنزيل.")
        try:
            resp = requests.get(
                f['link'], stream=True, timeout=(10, 300),
                headers={'User-Agent': UA,
                         'Cookie': 'accountToken=' + token})
        except requests.RequestException:
            raise RuntimeError(_GOFILE_TRANSIENT)
        with resp:
            if resp.status_code == 429:
                raise _rate_limited(f['link'], resp.headers)
            if resp.status_code != 200:
                raise RuntimeError(f'gofile رفض ({resp.status_code}).')
            ctype = resp.headers.get('Content-Type', '')
            if 'text/html' in ctype and 'html' not in f['mimetype']:
                raise RuntimeError('gofile رفض: اللي رجع صفحة مش ملف.')
            got = 0
            try:
                with open(out, 'wb') as fh:
                    for chunk in resp.iter_content(1 << 20):
                        if not chunk:
                            continue
                        got += len(chunk)
                        if got > cap:
                            raise RuntimeError(
                                f"gofile رفض: {name} حجمه {_human_size(got)} "
                                f"وده أكبر من السقف {_human_size(cap)}.")
                        fh.write(chunk)
                        if total:
                            progress(10 + 45 * (done + got) / total,
                                     f'بينزّل: {(done + got) / 1e6:.0f} ميجا')
            except requests.RequestException:
                raise RuntimeError(_GOFILE_TRANSIENT)
            except RuntimeError:
                if os.path.exists(out):
                    os.remove(out)
                raise
        if f['size'] and got != f['size']:
            os.remove(out)
            raise RuntimeError(
                f"gofile رفض: {name} نزل ناقص "
                f"({_human_size(got)} من {_human_size(f['size'])}).")
        done += got
        paths.append(out)
    return paths


_YOUTUBE_HOSTS = ('youtube.com', 'youtu.be', 'youtube-nocookie.com')
# يوتيوب رجع بقرار بلال في 2026-12-25: التنزيل على سيرفر Botkeep المجاني
# عبر خدمة الاستخراج المستقلة، وبعدين الرفع على Drive. الرانر نفسه ما
# بينزّلش يوتيوب أبدًا: عناوين GitHub بتاخد فحص روبوت (3 من 3)، ولو
# الخدمة رفضت أو مش مظبوطة بيقف ويقول السبب، من غير محاولة بديلة.
# الجملة دي موجودة أصلًا في كود الخدمة، وبتتقال لما عنوانها أو مفتاحها
# مش محطوطين عند الرانر.
YOUTUBE_SERVICE_UNCONFIGURED = 'يوتيوب بيعدي على سيرفر Botkeep وهو مش مظبوط لسه.'
# سقف السحب من الخدمة: نفس سقفها الافتراضي على ديسك الواحد جيجا،
# وزيادة بسيطة عشان اختلاف التقريب ما يوقعش ملف سليم على آخر بايت.
YOUTUBE_SERVICE_MAX_BYTES = 320_000_000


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



def _service_base():
    """Validated extractor-service base URL + key from the environment.

    The key only ever travels to this exact origin over https (http is
    allowed for a localhost test service only), with redirects refused,
    so a misconfigured or redirected address cannot collect it.
    """
    base = (os.environ.get('TRANSFER_SERVER_URL') or '').strip().rstrip('/')
    key = (os.environ.get('TRANSFER_SERVICE_KEY') or '').strip()
    if not base or not key:
        raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
    u = urllib.parse.urlparse(base)
    local = u.hostname in ('127.0.0.1', 'localhost', '::1')
    if u.scheme != 'https' and not (local and u.scheme == 'http'):
        raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
    if not u.hostname or u.username or u.password or u.query or u.fragment:
        raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
    return base, key


def _service_error(resp):
    """The service's one Arabic sentence, exactly as it sent it."""
    try:
        msg = (resp.json() or {}).get('error')
    except Exception:
        msg = None
    return RuntimeError(msg or YOUTUBE_SERVICE_UNCONFIGURED)


def _youtube_service_download(url, dest_dir, progress):
    """Fetch one YouTube video through the Botkeep extractor service.

    Async job contract: create, poll, stream the file down, delete the
    job. Any refusal surfaces the service's own sentence; there is no
    fallback download on this runner.
    """
    base, key = _service_base()
    headers = {'X-Service-Key': key}
    progress(5, 'بينزّل من الرابط…')
    try:
        r = requests.post(base + '/api/service/youtube', headers=headers,
                          json={'url': url, 'quality': 720},
                          timeout=(10, 60), allow_redirects=False)
    except requests.RequestException:
        raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
    if r.status_code != 202:
        raise _service_error(r)
    try:
        job_id = (r.json() or {}).get('jobId')
    except Exception:
        job_id = None
    if not job_id or not re.fullmatch(r'[A-Za-z0-9_-]+', str(job_id)):
        raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
    job_url = base + '/api/service/youtube/' + str(job_id)
    try:
        deadline = time.time() + 50 * 60
        while True:
            if time.time() > deadline:
                raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
            time.sleep(10)
            try:
                st = requests.get(job_url, headers=headers,
                                  timeout=(10, 60), allow_redirects=False)
            except requests.RequestException:
                continue  # عطل شبكة عابر أثناء المتابعة مش نهاية المهمة
            if st.status_code != 200:
                raise _service_error(st)
            try:
                state = st.json() or {}
            except Exception:
                raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
            if state.get('state') == 'error':
                raise RuntimeError(state.get('error') or YOUTUBE_SERVICE_UNCONFIGURED)
            if state.get('state') == 'done':
                break
            progress(20, 'بينزّل من الرابط…')
        progress(35, 'بينزّل من الرابط…')
        with requests.get(job_url + '/file', headers=headers, stream=True,
                          timeout=(10, 300), allow_redirects=False) as resp:
            if resp.status_code != 200:
                raise _service_error(resp)
            name = urllib.parse.unquote(resp.headers.get('X-Filename') or '')
            name = os.path.basename(name.replace('\\', '/')).strip()
            ext = os.path.splitext(name)[1].lower()
            if ext not in ('.mp4', '.m4v', '.mov', '.mkv', '.webm'):
                name, ext = 'video.mp4', '.mp4'
            if not name or name.startswith('.'):
                name = 'video' + ext
            out = os.path.join(dest_dir, name)
            total = int(resp.headers.get('Content-Length') or 0)
            if total > YOUTUBE_SERVICE_MAX_BYTES:
                raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
            got = 0
            with open(out, 'wb') as f:
                for chunk in resp.iter_content(1 << 20):
                    got += len(chunk)
                    if got > YOUTUBE_SERVICE_MAX_BYTES:
                        raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
                    f.write(chunk)
                    if total:
                        progress(35 + 20 * got / total, f'بينزّل: {got/1e6:.0f} ميجا')
            if not got or (total and got != total):
                raise RuntimeError(YOUTUBE_SERVICE_UNCONFIGURED)
        return out
    finally:
        try:
            requests.delete(job_url, headers=headers,
                            timeout=(10, 30), allow_redirects=False)
        except requests.RequestException:
            pass


def resolve_and_download_files(url, dest_dir, progress):
    """Return local paths for this url: one file, or every gofile file."""
    url = url.strip()
    if is_youtube_url(url):
        return [_youtube_service_download(url, dest_dir, progress)]
    code = _gofile_code(url)
    if code:
        return _gofile_download(code, dest_dir, progress)
    m = re.search(r'drive\.google\.com/(?:file/d/|open\?id=|uc\?id=)([A-Za-z0-9_-]{10,})', url)
    if m:
        return [_drive_download(m.group(1), dest_dir, progress)]
    ytdlp = os.environ.get('YTDLP') or shutil.which('yt-dlp')
    if ytdlp and not re.search(r'\.(mp4|mov|m4v|webm|mkv)(\?|$)', url, re.I):
        return [_rename_for_upload(_ytdlp(ytdlp, url, dest_dir, progress), url)]
    return [_rename_for_upload(_http_download(url, dest_dir, progress), url)]


def resolve_and_download(url, dest_dir, progress):
    """Return path of a local media file for this url.

    Single-file callers only (the web page): a multi-file gofile folder
    downloads in full and this returns its first file. The runner uses
    resolve_and_download_files so every file reaches Drive.
    """
    return resolve_and_download_files(url, dest_dir, progress)[0]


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
    # مفيش كوكيز حساب في أي مسار: اللي بينزل هو المتاح لغير المسجلين.
    # سقف 1080 مع بدائل: لو مفيش دمج صوت وصورة بينزل بأحسن ملف جاهز بدل ما يفشل.
    fmt = 'bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b'
    cmd = [binary, '--no-config', '--no-plugin-dirs', '-f', fmt,
           '--merge-output-format', 'mp4', '-o', out, '--no-playlist',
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
            return os.path.join(dest_dir, f)
    raise RuntimeError('التنزيل خلص من غير ملف.')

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
