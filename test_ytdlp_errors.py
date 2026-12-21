import sys, unittest
sys.path.insert(0, __file__.rsplit('/',1)[0])
from server import _ytdlp_error
class T(unittest.TestCase):
    def test_429_no_retry(self): self.assertFalse(_ytdlp_error('HTTP Error 429: Too Many Requests')[1])
    def test_bot_no_retry(self):
        e,t=_ytdlp_error("Sign in to confirm you're not a bot"); self.assertFalse(t); self.assertIn('فحص روبوت',str(e))
    def test_5xx_retries(self): self.assertTrue(_ytdlp_error('HTTP Error 503: Service Unavailable')[1])
    def test_timeout_retries(self): self.assertTrue(_ytdlp_error('The read operation timed out')[1])
    def test_private_no_retry(self): self.assertFalse(_ytdlp_error('Private video. Sign in')[1])
    def test_facebook_no_video(self):
        e,t=_ytdlp_error('[facebook] 1: No video found. Check if this post is accessible in your browser without being logged-in.')
        self.assertFalse(t); self.assertIn('لغير المسجلين',str(e))
if __name__=='__main__': unittest.main()
