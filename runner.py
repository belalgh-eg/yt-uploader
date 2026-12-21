#!/usr/bin/env python3
"""GitHub Actions runner: download a video link and upload it to the channel.

Env: VIDEO_URL (required), TITLE, DESCRIPTION, TAGS, PRIVACY (public|private),
     TOKEN_JSON, CLIENT_JSON (repo secrets), YTDLP (optional path).
Writes the watch URL to $GITHUB_STEP_SUMMARY and prints it.
"""
import os, sys, tempfile, shutil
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

    def progress(pct, msg):
        print(f'[{pct:5.1f}%] {msg}', flush=True)

    tmp = tempfile.mkdtemp(prefix='job-')
    try:
        path = server.resolve_and_download(url, tmp, progress)
        progress(55, f'نزل الملف: {os.path.getsize(path)/1e6:.1f} ميجا')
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
    sys.exit(main())
