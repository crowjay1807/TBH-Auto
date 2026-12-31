import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tbh_v1_1 import updates as u


class UpdatesTest(unittest.TestCase):
    def setUp(self):
        self.payload = b"test file"
        self.asset = dict(name=u.NAME, size=len(self.payload),
                          browser_download_url=u.SITE+"/releases/download/v99.0.0/"+u.NAME,
                          digest="sha256:"+hashlib.sha256(self.payload).hexdigest())
        self.info = dict(tag_name="v99.0.0",draft=False,prerelease=False,assets=[self.asset])

    def test_metadata(self):
        self.assertIsNone(u.release(dict(self.info, tag_name="v1.2.0")))
        self.assertIsNone(u.release(dict(self.info, prerelease=True)))
        self.assertIsNone(u.release(dict(self.info, tag_name="v"+u.APP_VERSION)))
        for key in ("digest","browser_download_url","name"):
            with self.assertRaises(ValueError):
                u.release(dict(self.info,assets=[dict(self.asset,**{key:"bad"})]))

    def test_download(self):
        asset = u.release(self.info)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for data in (b"bad bytes",self.payload+b"!",self.payload):
                response = io.BytesIO(data)
                response.geturl = lambda:asset[1]
                with patch.object(u,"urlopen",return_value=response):
                    if data == self.payload:
                        self.assertEqual(u.download(asset,folder).read_bytes(),data)
                    else:
                        with self.assertRaises(ValueError):
                            u.download(asset,folder)
                        self.assertFalse((folder/u.PENDING).exists())
