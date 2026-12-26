#!/usr/bin/env python3
"""GitHub Actions runner: download a video link and upload it to the channel.

Env: VIDEO_URL (required), TITLE, DESCRIPTION, TAGS, PRIVACY (public|private),
     TOKEN_JSON, CLIENT_JSON (repo secrets), YTDLP (optional path),
     TRANSFER_SERVER_URL + TRANSFER_SERVICE_KEY (YouTube extractor service),
     GOFILE_WT_SALT + GOFILE_MAX_FILE_BYTES (optional gofile overrides).
YouTube sources always land on Drive (Bilal, 2026-12-25), and gofile
sources do too: every file in the folder uploads one by one into the
'YT Uploader' Drive folder, whatever DESTINATION says. Every other
source keeps the chosen destination.
Writes the watch URL to $GITHUB_STEP_SUMMARY and prints it.
"""
import json, mimetypes, os, sys, tempfile, shutil, time
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server


def main():
    url = (os.environ.get('VIDEO_URL') or '').strip()
    if not url:
        print('VIDEO_URL is empty', file=sys.stderr)
        return 2
    title = (os.environ.get('TITLE') or '').strip() or 'AI ANIME FIGHT'
    desc = (os.environ.get('DESCRIPTION') or '').strip()
    tags = [t.strip() for t in (os.environ.get('TAGS') or '').split(',') if t.strip()]
    publish = (os.environ.get('PRIVACY') or 'public').strip().lower() != 'private'
    destination = (os.environ.get('DESTINATION') or 'youtube').strip().lower()
    if server.is_youtube_url(url) or server.is_gofile_url(url):
        destination = 'drive'
    share = (os.environ.get('SHARE') or '0').strip() in ('1', 'true', 'yes')

    def progress(pct, msg):
        print(f'[{pct:5.1f}%] {msg}', flush=True)

    tmp = tempfile.mkdtemp(prefix='job-')
    try:
        paths = server.resolve_and_download_files(url, tmp, progress)
        for path in paths:
            progress(55, f'نزل الملف: {os.path.getsize(path)/1e6:.1f} ميجا')
        if destination == 'drive':
            lines = []
            for path in paths:
                link = drive_upload(path, progress, share)
                print('DRIVE', link)
                lines.append(f'- file: {os.path.basename(path)}\n- drive: {link}\n')
            _summary(''.join(lines))
            return 0
        path = paths[0]
        if destination == 'gofile':
            link = gofile_upload(path, progress)
            print('GOFILE', link)
            _summary(f'- file: {os.path.basename(path)}\n- gofile: {link}\n')
            return 0
        watch = server.youtube_upload(path, title, desc, tags, publish, progress)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('WATCH', watch)
    _summary(f'- title: {title}\n- watch: {watch}\n')
    return 0


def _summary(text):
    summ = os.environ.get('GITHUB_STEP_SUMMARY')
    if summ:
        with open(summ, 'a') as f:
            f.write('### Uploaded\n\n' + text)


def drive_upload(path, progress, share=False):
    """Upload one file to the 'YT Uploader' folder in the user's Drive. Returns the file link."""
    raw = os.environ.get('GDRIVE_TOKEN_JSON') or ''
    if not raw:
        raise RuntimeError('مفيش توكن درايف (GDRIVE_TOKEN_JSON).')
    tok = json.loads(raw)
    client = os.environ.get('CLIENT_JSON') or ''
    cl = json.loads(client)
    cl = cl.get('installed') or cl.get('web') or cl
    if tok.get('expires_at', 0) < time.time():
        r = requests.post('https://oauth2.googleapis.com/token', data={
            'client_id': cl['client_id'], 'client_secret': cl['client_secret'],
            'grant_type': 'refresh_token', 'refresh_token': tok['refresh_token']}, timeout=60)
        r.raise_for_status()
        tok['access_token'] = r.json()['access_token']
    auth = {'Authorization': 'Bearer ' + tok['access_token']}
    progress(60, 'بدوّر على مجلد YT Uploader في الدرايف…')
    q = "name='YT Uploader' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    r = requests.get('https://www.googleapis.com/drive/v3/files',
                     params={'q': q, 'fields': 'files(id,name)'}, headers=auth, timeout=60)
    r.raise_for_status()
    files = r.json().get('files') or []
    if files:
        folder = files[0]['id']
    else:
        r = requests.post('https://www.googleapis.com/drive/v3/files', headers=auth, timeout=60,
                          json={'name': 'YT Uploader', 'mimeType': 'application/vnd.google-apps.folder'})
        r.raise_for_status()
        folder = r.json()['id']
        progress(63, 'عملت مجلد YT Uploader في الدرايف')
    progress(70, 'بيرفع على Google Drive…')
    name = os.path.basename(path)
    # الـmime حسب امتداد الملف نفسه، مش video/mp4 ثابت لكل حاجة
    mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    with open(path, 'rb') as fh:
        r = requests.post(
            'https://www.googleapis.com/upload/drive/v3/files',
            params={'uploadType': 'multipart', 'fields': 'id,name,webViewLink'},
            headers=auth,
            files={
                'metadata': (None, json.dumps({'name': name, 'parents': [folder],
                                               'mimeType': mime}), 'application/json'),
                'file': (name, fh, mime),
            },
            timeout=3600,
        )
    if r.status_code not in (200, 201):
        raise RuntimeError(f'درايف رفض الرفع ({r.status_code}): {r.text[:300]}')
    d = r.json()
    if share:
        pr = requests.post(
            f'https://www.googleapis.com/drive/v3/files/{d["id"]}/permissions',
            headers=auth, json={'role': 'reader', 'type': 'anyone'}, timeout=60)
        progress(97, 'خليت الملف قابل للمشاركة' if pr.status_code in (200, 201) else f'المشاركة فشلت ({pr.status_code})')
    progress(95, f'اترفع على الدرايف: {d.get("name")}')
    return d.get('webViewLink') or ('https://drive.google.com/file/d/' + d['id'] + '/view')


def gofile_upload(path, progress):
    """Upload one file to gofile with a fresh guest account. Returns the download page URL."""
    progress(60, 'بيعمل حساب gofile مؤقت…')
    r = requests.post('https://api.gofile.io/accounts', timeout=60)
    r.raise_for_status()
    token = r.json()['data']['token']
    srv = requests.get('https://api.gofile.io/servers', timeout=60).json()['data']['servers'][0]['name']
    progress(65, f'بيرفع على gofile ({srv})…')
    size = os.path.getsize(path)
    with open(path, 'rb') as fh:
        resp = requests.post(
            f'https://{srv}.gofile.io/contents/uploadfile',
            headers={'Authorization': 'Bearer ' + token},
            files={'file': (os.path.basename(path), fh, 'application/octet-stream')},
            timeout=3600,
        )
    if resp.status_code != 200:
        raise RuntimeError(f'gofile رفض الرفع ({resp.status_code}): {resp.text[:300]}')
    data = resp.json()
    if data.get('status') != 'ok':
        raise RuntimeError('gofile رد: ' + str(data)[:300])
    progress(95, f'اترفع {size/1e6:.1f} ميجا على gofile')
    d = data['data']
    direct = f"https://{srv}.gofile.io/download/web/{d['id']}/{d['name']}"
    print('GOFILE_DIRECT', direct)
    return d['downloadPage']


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        # سطر ثابت التطبيق بيقراه ويعرضه، بدل ما يقول failure وخلاص
        print('REASON', str(e).replace('\n', ' ')[:300], flush=True)
        raise
