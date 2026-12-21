import io, os, sys, tempfile, unittest, urllib.parse
from unittest import mock

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import requests
import server

KEY = 'test-key-not-a-real-secret'
ENV = {'TRANSFER_SERVER_URL': 'https://yt-service.example/',
       'TRANSFER_SERVICE_KEY': KEY}


def progress(pct, msg):
    pass


class FakeResponse:
    def __init__(self, status=200, body=b'', headers=None, json_data=None, fail_midway=False):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self._json = json_data
        self._fail = fail_midway

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def json(self):
        if self._json is None:
            raise ValueError('not json')
        return self._json

    def iter_content(self, n):
        yield self._body[:4]
        if self._fail:
            raise requests.ConnectionError('dropped')
        yield self._body[4:]


class Routing(unittest.TestCase):
    def test_youtube_hosts(self):
        for u in ('https://www.youtube.com/watch?v=abc123XYZ_-',
                  'https://youtube.com/shorts/abc123XYZ',
                  'https://m.youtube.com/watch?v=x',
                  'https://music.youtube.com/watch?v=x',
                  'https://youtu.be/abc123XYZ?t=3',
                  'https://www.youtube-nocookie.com/embed/abc',
                  'http://YOUTUBE.COM/watch?v=x'):
            self.assertTrue(server.is_youtube_url(u), u)

    def test_not_youtube(self):
        for u in ('https://www.facebook.com/reel/123456789',
                  'https://www.tiktok.com/@a/video/123',
                  'https://youtube.com.evil.example/watch?v=x',
                  'https://notyoutube.com/watch?v=x',
                  'https://evil.example/?u=https://youtube.com/watch?v=x',
                  'https://youtu.be.evil.example/x',
                  'youtube.com/watch?v=x',
                  'ftp://youtube.com/x',
                  'not a link', '', 'https://'):
            self.assertFalse(server.is_youtube_url(u), u)

    def test_facebook_still_goes_to_ytdlp(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(server.shutil, 'which', return_value='/usr/bin/yt-dlp'), \
                mock.patch.object(server, '_ytdlp') as ytdlp, \
                mock.patch.object(server.requests, 'post') as post:
            src = os.path.join(d, 'source.mp4')
            open(src, 'wb').write(b'x')
            ytdlp.return_value = src
            out = server.resolve_and_download(
                'https://www.facebook.com/reel/123456789', d, progress)
            self.assertTrue(ytdlp.called)
            self.assertFalse(post.called)
            self.assertEqual(os.path.basename(out), 'facebook-123456789.mp4')


class Service(unittest.TestCase):
    def run_yt(self, fake, env=ENV, url='https://youtu.be/abc123XYZ_-'):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__('shutil').rmtree(d, ignore_errors=True))
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(server.requests, 'post', return_value=fake) as post, \
                mock.patch.object(server, '_ytdlp') as ytdlp:
            if not env:
                os.environ.pop('TRANSFER_SERVER_URL', None)
                os.environ.pop('TRANSFER_SERVICE_KEY', None)
            try:
                return d, server.resolve_and_download(url, d, progress), post, ytdlp
            except Exception as e:
                return d, e, post, ytdlp

    def test_success_streams_into_tmp(self):
        body = b'\x00' * 5000
        fake = FakeResponse(body=body, headers={
            'Content-Length': str(len(body)),
            'X-Filename': urllib.parse.quote('فيديو تجريبي.mp4'),
            'X-Video-Title': urllib.parse.quote('فيديو تجريبي')})
        d, out, post, ytdlp = self.run_yt(fake)
        self.assertEqual(os.path.basename(out), 'youtube-abc123XYZ_-.mp4')
        self.assertEqual(open(out, 'rb').read(), body)
        self.assertFalse(ytdlp.called)
        args, kw = post.call_args
        self.assertEqual(args[0], 'https://yt-service.example/api/service/youtube')
        self.assertEqual(kw['headers'], {'X-Service-Key': KEY})
        self.assertEqual(kw['json']['quality'], 1080)
        self.assertTrue(kw['stream'])
        self.assertGreaterEqual(kw['timeout'][1], 600)

    def test_key_never_printed(self):
        fake = FakeResponse(body=b'123456', headers={'Content-Length': '6',
                                                     'X-Filename': 'a.webm'})
        buf = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(buf):
            d, out, post, ytdlp = self.run_yt(fake)
        self.assertNotIn(KEY, buf.getvalue())
        self.assertTrue(out.endswith('.webm'))

    def test_server_sentence_is_the_reason_and_no_fallback(self):
        for code in ('bot-check', 'too-large', 'rate-limited', 'some-future-code'):
            sentence = 'يوتيوب طلب فحص روبوت من عنوان الخدمة دي كمان.'
            fake = FakeResponse(status=502, json_data={'error': sentence, 'code': code})
            d, e, post, ytdlp = self.run_yt(fake)
            self.assertIsInstance(e, RuntimeError)
            self.assertEqual(str(e), sentence)
            self.assertFalse(ytdlp.called, 'must never fall back to the runner')

    def test_error_without_sentence(self):
        d, e, post, ytdlp = self.run_yt(FakeResponse(status=500))
        self.assertIn('Railway', str(e))
        self.assertFalse(ytdlp.called)

    def test_not_configured(self):
        d, e, post, ytdlp = self.run_yt(FakeResponse(), env={})
        self.assertEqual(str(e), 'يوتيوب بيعدي على سيرفر Railway وهو مش مظبوط لسه.')
        self.assertFalse(post.called)
        self.assertFalse(ytdlp.called)

    def test_half_configured(self):
        d, e, post, ytdlp = self.run_yt(
            FakeResponse(), env={'TRANSFER_SERVER_URL': 'https://x.example',
                                 'TRANSFER_SERVICE_KEY': ''})
        self.assertIn('مش مظبوط', str(e))
        self.assertFalse(post.called)

    def test_network_failure(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch.object(server.requests, 'post',
                                  side_effect=requests.ConnectionError('nope')), \
                mock.patch.object(server, '_ytdlp') as ytdlp:
            with self.assertRaises(RuntimeError) as c:
                server.resolve_and_download('https://youtu.be/abc123XYZ', d, progress)
            self.assertEqual(str(c.exception),
                             'ما قدرناش نوصل لسيرفر Railway اللي بينزّل يوتيوب.')
            self.assertFalse(ytdlp.called)

    def test_truncated_and_empty(self):
        fake = FakeResponse(body=b'1234', headers={'Content-Length': '999'})
        d, e, post, ytdlp = self.run_yt(fake)
        self.assertIn('ناقص', str(e))
        self.assertEqual(os.listdir(d), [])
        fake = FakeResponse(body=b'', headers={'Content-Length': '0'})
        d, e, post, ytdlp = self.run_yt(fake)
        self.assertIn('ناقص', str(e))

    def test_drop_midway_leaves_no_partial(self):
        fake = FakeResponse(body=b'123456789', headers={'Content-Length': '9'},
                            fail_midway=True)
        d, e, post, ytdlp = self.run_yt(fake)
        self.assertIn('ما قدرناش نوصل', str(e))
        self.assertEqual(os.listdir(d), [])

    def test_hostile_filename(self):
        fake = FakeResponse(body=b'123456', headers={
            'Content-Length': '6',
            'X-Filename': urllib.parse.quote('../../etc/evil.sh')})
        d, out, post, ytdlp = self.run_yt(fake)
        self.assertEqual(os.path.dirname(os.path.abspath(out)), os.path.abspath(d))
        self.assertTrue(out.endswith('.mp4'))


if __name__ == '__main__':
    unittest.main()


class RunnerLine(unittest.TestCase):
    def test_runner_prints_reason_line(self):
        import subprocess
        env = {k: v for k, v in os.environ.items()
               if k not in ('TRANSFER_SERVER_URL', 'TRANSFER_SERVICE_KEY')}
        env.update({'VIDEO_URL': 'https://www.youtube.com/watch?v=abc123XYZ',
                     'DESTINATION': 'gofile'})
        p = subprocess.run([sys.executable, 'runner.py'], env=env,
                           cwd=__file__.rsplit('/', 1)[0],
                           capture_output=True, text=True, timeout=60)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('REASON يوتيوب بيعدي على سيرفر Railway وهو مش مظبوط لسه.',
                      p.stdout)
