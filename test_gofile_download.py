import hashlib, json, os, sys, tempfile, time, unittest
from unittest import mock

sys.path.insert(0, __file__.rsplit('/', 1)[0])
import runner
import server


def progress(pct, msg):
    pass


class FakeResp:
    def __init__(self, status=200, payload=None, headers=None, chunks=()):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self._chunks = chunks
        self.text = json.dumps(payload) if payload is not None else ''

    def json(self):
        if self._payload is None:
            raise ValueError('no json')
        return self._payload

    def iter_content(self, _n):
        return iter(self._chunks)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def file_child(fid, name, body, mimetype='video/mp4'):
    return {'id': fid, 'type': 'file', 'name': name, 'size': len(body),
            'link': f'https://store.example/{fid}', 'mimetype': mimetype}


def ok(children, has_next=False, metadata_inside=True):
    data = {'children': children}
    payload = {'status': 'ok', 'data': data}
    if metadata_inside:
        data['metadata'] = {'hasNextPage': has_next}
    else:
        payload['metadata'] = {'hasNextPage': has_next}
    return FakeResp(200, payload)


class GoFileFake:
    """محاكاة requests: حساب ضيف + contents + تنزيل ملفات، من غير شبكة."""

    def __init__(self, contents, downloads):
        # contents: {(content_id, page): FakeResp}
        # downloads: {link: bytes}
        self.contents = contents
        self.downloads = downloads
        self.post_calls = []
        self.get_calls = []

    def post(self, url, **kwargs):
        self.post_calls.append((url, kwargs))
        assert url == 'https://api.gofile.io/accounts', url
        return FakeResp(200, {'status': 'ok', 'data': {'token': 'guest-token'}})

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        if url.startswith('https://api.gofile.io/contents/'):
            content_id = url.rsplit('/', 1)[1]
            page = (kwargs.get('params') or {}).get('page', 1)
            return self.contents[(content_id, page)]
        body = self.downloads[url]
        return FakeResp(200, headers={'Content-Length': str(len(body))},
                        chunks=[body[:3], body[3:]])

    def download_urls(self):
        return [u for u, _ in self.get_calls
                if not u.startswith('https://api.gofile.io/')]


def run_download(fake, dest, url='https://gofile.io/d/AbC123', env=None):
    with mock.patch.dict(os.environ, env or {}), \
            mock.patch.object(server.requests, 'post', fake.post), \
            mock.patch.object(server.requests, 'get', fake.get):
        return server.resolve_and_download_files(url, dest, progress)


class GoFileDownload(unittest.TestCase):
    def test_single_file_with_guest_and_website_token(self):
        body = b'lecture-bytes'
        fake = GoFileFake(
            {('AbC123', 1): ok({'f1': file_child('f1', 'lecture.mp4', body)})},
            {'https://store.example/f1': body})
        fixed_now = 1_800_000_000
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(server.time, 'time', return_value=fixed_now):
            paths = run_download(fake, d, env={'GOFILE_WT_SALT': 'testsalt'})
            self.assertEqual([os.path.basename(p) for p in paths], ['lecture.mp4'])
            with open(paths[0], 'rb') as fh:
                self.assertEqual(fh.read(), body)
        # هيدر الموقع محسوب من نفس الـUA واللغة اللي اتبعتوا، والملح من البيئة
        contents_kwargs = fake.get_calls[0][1]
        headers = contents_kwargs['headers']
        expected = hashlib.sha256(
            f"{server.UA}::{server.GOFILE_LANG}::guest-token::"
            f"{fixed_now // 14400}::testsalt".encode()).hexdigest()
        self.assertEqual(headers['X-Website-Token'], expected)
        self.assertEqual(headers['User-Agent'], server.UA)
        self.assertEqual(headers['X-BL'], server.GOFILE_LANG)
        self.assertEqual(headers['Authorization'], 'Bearer guest-token')
        # تنزيل الملف بكوكي حساب الضيف
        download_kwargs = fake.get_calls[1][1]
        self.assertEqual(download_kwargs['headers']['Cookie'],
                         'accountToken=guest-token')

    def test_folder_many_files_subfolder_and_pagination(self):
        a, b, c, e = b'aaa', b'bbbbb', b'cc', b'eeee'
        fake = GoFileFake(
            {('AbC123', 1): ok(
                {'f1': file_child('f1', 'a.mp4', a),
                 'sub1': {'id': 'sub1', 'type': 'folder', 'name': 'محاضرات'}},
                has_next=True, metadata_inside=False),
             ('AbC123', 2): ok(
                 {'f2': file_child('f2', 'b.pdf', b, 'application/pdf')}),
             ('sub1', 1): ok(
                 {'f3': file_child('f3', 'c.mp4', c),
                  'sub2': {'id': 'sub2', 'type': 'folder', 'name': 'أسبوع أول'}}),
             ('sub2', 1): ok({'f4': file_child('f4', 'a.mp4', e)})},
            {'https://store.example/f1': a, 'https://store.example/f2': b,
             'https://store.example/f3': c, 'https://store.example/f4': e})
        with tempfile.TemporaryDirectory() as d:
            paths = run_download(fake, d)
            names = [os.path.basename(p) for p in paths]
            # الفولدرات الفرعية تتفرد والاسم بيسبقه اسم الفولدر الفرعي،
            # فـa.mp4 اللي جوه ما تصادمش مع a.mp4 اللي بره
            self.assertEqual(names, ['a.mp4', 'محاضرات - c.mp4',
                                     'محاضرات - أسبوع أول - a.mp4', 'b.pdf'])
            for path, body in zip(paths, (a, c, e, b)):
                with open(path, 'rb') as fh:
                    self.assertEqual(fh.read(), body)
        pages = [(u.rsplit('/', 1)[1], kw['params']['page'])
                 for u, kw in fake.get_calls if '/contents/' in u]
        self.assertIn(('AbC123', 2), pages)

    def test_bad_link_surfaces_not_found(self):
        fake = GoFileFake(
            {('BadCode', 1): FakeResp(200, {'status': 'error-notFound',
                                            'data': {}})},
            {})
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError) as ctx:
                run_download(fake, d, url='https://gofile.io/d/BadCode')
            self.assertEqual(str(ctx.exception), 'gofile رفض (error-notFound).')
            self.assertEqual(os.listdir(d), [])
        self.assertEqual(fake.download_urls(), [])

    def test_not_premium_surfaces_status(self):
        fake = GoFileFake(
            {('AbC123', 1): FakeResp(200, {'status': 'error-notPremium',
                                           'data': {}})},
            {})
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError) as ctx:
                run_download(fake, d)
            self.assertEqual(str(ctx.exception),
                             'gofile رفض (error-notPremium).')
            self.assertEqual(os.listdir(d), [])
        self.assertEqual(fake.download_urls(), [])

    def test_oversize_refused_before_any_download(self):
        big = file_child('f1', 'big.mp4', b'x')
        big['size'] = 5_000_000
        fake = GoFileFake({('AbC123', 1): ok({'f1': big})}, {})
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError) as ctx:
                run_download(fake, d, env={'GOFILE_MAX_FILE_BYTES': '2000000'})
            message = str(ctx.exception)
            self.assertIn('big.mp4', message)
            self.assertIn('5 ميجا', message)
            self.assertIn('السقف 2 ميجا', message)
            self.assertEqual(os.listdir(d), [])
        self.assertEqual(fake.download_urls(), [])

    def test_gofile_url_detection(self):
        for u in ('https://gofile.io/d/AbC123', 'https://www.gofile.io/d/AbC123',
                  'http://gofile.io/d/AbC123/'):
            self.assertTrue(server.is_gofile_url(u), u)
        for u in ('https://gofile.io.evil.example/d/AbC123',
                  'https://evil.example/d/AbC123',
                  'https://gofile.io/upload', 'gofile.io/d/AbC123', ''):
            self.assertFalse(server.is_gofile_url(u), u)


class RunnerRouting(unittest.TestCase):
    def test_gofile_source_forces_drive_and_uploads_each_file(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for name in ('a.mp4', 'محاضرات - c.mp4'):
                path = os.path.join(d, name)
                with open(path, 'wb') as fh:
                    fh.write(b'x')
                paths.append(path)
            env = {'VIDEO_URL': 'https://gofile.io/d/AbC123',
                   'DESTINATION': 'youtube'}
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(server, 'resolve_and_download_files',
                                      return_value=paths), \
                    mock.patch.object(runner, 'drive_upload',
                                      side_effect=['https://drive.example/1',
                                                   'https://drive.example/2']) as drive, \
                    mock.patch.object(server, 'youtube_upload') as youtube, \
                    mock.patch.object(runner, 'gofile_upload') as gofile:
                self.assertEqual(runner.main(), 0)
            self.assertEqual([c.args[0] for c in drive.call_args_list], paths)
            self.assertFalse(youtube.called)
            self.assertFalse(gofile.called)

    def test_drive_upload_mime_by_extension(self):
        captured = {}

        def fake_get(url, **kwargs):
            return FakeResp(200, {'files': [{'id': 'folder1',
                                             'name': 'YT Uploader'}]})

        def fake_post(url, **kwargs):
            captured.update(kwargs)
            return FakeResp(200, {'id': 'file1', 'name': 'x',
                                  'webViewLink': 'https://drive.example/x'})

        env = {'GDRIVE_TOKEN_JSON': json.dumps(
                   {'access_token': 'tok', 'expires_at': time.time() + 3600}),
               'CLIENT_JSON': json.dumps({'installed': {'client_id': 'c',
                                                         'client_secret': 's'}})}
        for name, mime in (('lecture.pdf', 'application/pdf'),
                           ('lecture.mp4', 'video/mp4'),
                           ('lecture.unknownext', 'application/octet-stream')):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, name)
                with open(path, 'wb') as fh:
                    fh.write(b'x')
                with mock.patch.dict(os.environ, env), \
                        mock.patch.object(runner.requests, 'get', fake_get), \
                        mock.patch.object(runner.requests, 'post', fake_post):
                    runner.drive_upload(path, progress)
            self.assertEqual(captured['files']['file'][2], mime, name)
            metadata = json.loads(captured['files']['metadata'][1])
            self.assertEqual(metadata['mimeType'], mime, name)
            self.assertEqual(metadata['parents'], ['folder1'], name)


if __name__ == '__main__':
    unittest.main()
