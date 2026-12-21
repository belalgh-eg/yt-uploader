#!/usr/bin/env python3
"""GitHub Actions runner: download a video link and upload it to the channel.

Env: VIDEO_URL (required), TITLE, DESCRIPTION, TAGS, PRIVACY (public|private),
     TOKEN_JSON, CLIENT_JSON (repo secrets), YTDLP (optional path).
Writes the watch URL to $GITHUB_STEP_SUMMARY and prints it.
"""
import os, sys, tempfile, shutil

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

    def progress(pct, msg):
        print(f'[{pct:5.1f}%] {msg}', flush=True)

    tmp = tempfile.mkdtemp(prefix='job-')
    try:
        path = server.resolve_and_download(url, tmp, progress)
        progress(55, f'نزل الملف: {os.path.getsize(path)/1e6:.1f} ميجا')
        watch = server.youtube_upload(path, title, desc, tags, publish, progress)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('WATCH', watch)
    summ = os.environ.get('GITHUB_STEP_SUMMARY')
    if summ:
        with open(summ, 'a') as f:
            f.write(f'### Uploaded\n\n- title: {title}\n- watch: {watch}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
