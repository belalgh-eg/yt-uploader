"""Format selection: always ask for the best video + best audio, no resolution cap."""
import os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server


class FormatSelection(unittest.TestCase):
    def _cmd(self, ffmpeg_path):
        captured = {}

        def fake_run(cmd, **kw):
            captured['cmd'] = cmd
            open(os.path.join(captured['dir'], 'source.mp4'), 'wb').write(b'x')
            return mock.Mock(returncode=0, stdout='', stderr='')

        def fake_which(name):
            if name == 'ffmpeg':
                return ffmpeg_path
            if name == 'node':
                return None
            return None

        d = tempfile.mkdtemp()
        captured['dir'] = d
        with mock.patch.object(server.subprocess, 'run', side_effect=fake_run), \
             mock.patch.object(server.shutil, 'which', side_effect=fake_which):
            server._ytdlp('/usr/bin/yt-dlp', 'https://www.facebook.com/reel/1/', d, lambda p, m: None)
        return captured['cmd']

    def _fmt(self, cmd):
        return cmd[cmd.index('-f') + 1]

    def test_best_video_plus_best_audio_with_merge(self):
        cmd = self._cmd('/usr/bin/ffmpeg')
        self.assertEqual(self._fmt(cmd), 'bv*+ba/b')
        self.assertIn('--merge-output-format', cmd)
        self.assertEqual(cmd[cmd.index('--merge-output-format') + 1], 'mp4')

    def test_no_resolution_cap(self):
        cmd = self._cmd('/usr/bin/ffmpeg')
        self.assertNotIn('height<=', self._fmt(cmd),
                         'a height cap makes vertical reels fall back to a lower rendition')

    def test_falls_back_to_muxed_when_no_ffmpeg(self):
        cmd = self._cmd(None)
        self.assertEqual(self._fmt(cmd), 'b')
        self.assertNotIn('--merge-output-format', cmd)

    def test_describe_media_reports_resolution(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'source.mp4')
        open(path, 'wb').write(b'x' * 2000000)
        fake = mock.Mock(returncode=0, stdout='1080x1920\n', stderr='')
        with mock.patch.object(server.shutil, 'which', return_value='/usr/bin/ffprobe'), \
             mock.patch.object(server.subprocess, 'run', return_value=fake):
            text = server._describe_media(path)
        self.assertIn('1080x1920', text)
        self.assertIn('2 ميجا', text)


if __name__ == '__main__':
    unittest.main()
