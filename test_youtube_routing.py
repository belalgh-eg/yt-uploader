import os, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import server

UNCONFIGURED = 'يوتيوب بيعدي على سيرفر Botkeep وهو مش مظبوط لسه.'
ENV = {'TRANSFER_SERVER_URL': 'https://service.example',
       'TRANSFER_SERVICE_KEY': 'test-key'}


def progress(pct, msg):
    pass


class FakeResp:
    def __init__(self, status, payload=None, headers=None, chunks=()):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self._chunks = chunks

    def json(self):
        if self._payload is None:
            raise ValueError('no json')
        return self._payload

    def iter_content(self, _n):
        return iter(self._chunks)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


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
                mock.patch.object(server, '_ytdlp') as ytdlp:
            src = os.path.join(d, 'source.mp4')
            with open(src, 'wb') as f:
                f.write(b'x')
            ytdlp.return_value = src
            out = server.resolve_and_download(
                'https://www.facebook.com/reel/123456789', d, progress)
            self.assertTrue(ytdlp.called)
            self.assertEqual(os.path.basename(out), 'facebook-123456789.mp4')

    def test_youtube_without_service_config_stops_before_any_attempt(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(server, '_ytdlp') as ytdlp, \
                mock.patch.object(server.requests, 'post') as post, \
                mock.patch.object(server.requests, 'get') as get:
            with self.assertRaises(RuntimeError) as c:
                server.resolve_and_download(
                    'https://www.youtube.com/watch?v=abc123XYZ', d, progress)
            self.assertEqual(str(c.exception), UNCONFIGURED)
            self.assertFalse(ytdlp.called)
            self.assertFalse(post.called)
            self.assertFalse(get.called)
            self.assertEqual(os.listdir(d), [])

    def test_youtube_goes_through_service_job_to_file(self):
        body = b'fake-video-bytes'
        post = mock.Mock(return_value=FakeResp(202, {'jobId': 'job-1', 'state': 'working'}))
        gets = [FakeResp(200, {'state': 'working'}),
                FakeResp(200, {'state': 'done', 'filename': 'lecture.mp4', 'size': len(body)}),
                FakeResp(200, headers={'X-Filename': 'lecture.mp4',
                                       'Content-Length': str(len(body))},
                         chunks=[body[:5], body[5:]])]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch.object(server.time, 'sleep'), \
                mock.patch.object(server, '_ytdlp') as ytdlp, \
                mock.patch.object(server.requests, 'post', post), \
                mock.patch.object(server.requests, 'get', side_effect=gets) as get, \
                mock.patch.object(server.requests, 'delete') as delete:
            out = server.resolve_and_download(
                'https://www.youtube.com/watch?v=abc123XYZ', d, progress)
            self.assertFalse(ytdlp.called, 'runner never downloads YouTube itself')
            self.assertEqual(os.path.basename(out), 'lecture.mp4')
            with open(out, 'rb') as f:
                self.assertEqual(f.read(), body)
            args, kwargs = post.call_args
            self.assertEqual(args[0], 'https://service.example/api/service/youtube')
            self.assertEqual(kwargs['json']['quality'], 720)
            self.assertEqual(kwargs['headers']['X-Service-Key'], 'test-key')
            self.assertFalse(kwargs['allow_redirects'])
            self.assertEqual(get.call_count, 3)
            delete.assert_called_once()

    def test_service_refusal_sentence_surfaces_without_fallback(self):
        sentence = 'يوتيوب رفض الطلب بفحص روبوت.'
        post = mock.Mock(return_value=FakeResp(202, {'jobId': 'job-2', 'state': 'working'}))
        gets = [FakeResp(200, {'state': 'error', 'code': 'refused', 'error': sentence})]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, ENV), \
                mock.patch.object(server.time, 'sleep'), \
                mock.patch.object(server, '_ytdlp') as ytdlp, \
                mock.patch.object(server.requests, 'post', post), \
                mock.patch.object(server.requests, 'get', side_effect=gets), \
                mock.patch.object(server.requests, 'delete'):
            with self.assertRaises(RuntimeError) as c:
                server.resolve_and_download('https://youtu.be/abc123XYZ', d, progress)
            self.assertEqual(str(c.exception), sentence)
            self.assertFalse(ytdlp.called)
            self.assertEqual(os.listdir(d), [])

    def test_service_url_must_be_https_without_credentials(self):
        for bad in ('http://service.example', 'https://user:pass@service.example',
                    'https://service.example/?x=1', 'not-a-url'):
            with mock.patch.dict(os.environ, {'TRANSFER_SERVER_URL': bad,
                                              'TRANSFER_SERVICE_KEY': 'k'}):
                with self.assertRaises(RuntimeError) as c:
                    server._service_base()
                self.assertEqual(str(c.exception), UNCONFIGURED, bad)
        with mock.patch.dict(os.environ, {'TRANSFER_SERVER_URL': 'http://127.0.0.1:3000',
                                          'TRANSFER_SERVICE_KEY': 'k'}):
            self.assertEqual(server._service_base()[0], 'http://127.0.0.1:3000')

    def test_runner_prints_reason_line(self):
        env = dict(os.environ)
        env.pop('TRANSFER_SERVER_URL', None)
        env.pop('TRANSFER_SERVICE_KEY', None)
        env.update({'VIDEO_URL': 'https://www.youtube.com/watch?v=abc123XYZ',
                    'DESTINATION': 'gofile'})
        p = subprocess.run([sys.executable, 'runner.py'], env=env,
                           cwd=__file__.rsplit('/', 1)[0],
                           capture_output=True, text=True, timeout=60)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('REASON ' + UNCONFIGURED, p.stdout)


if __name__ == '__main__':
    unittest.main()
