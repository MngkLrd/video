"""Regression cases for reading Clipper's movie headers in thumbnail requests."""
from pathlib import Path
import tempfile
import unittest

from clipper.server import _mp4_seconds


def box(kind, data, large=False):
    if large:
        return (1).to_bytes(4, 'big') + kind + (16 + len(data)).to_bytes(8, 'big') + data
    return (len(data) + 8).to_bytes(4, 'big') + kind + data


class ExportDuration(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'Готовый ролик.mp4'
            path.write_bytes(data)
            return _mp4_seconds(path, len(data))

    def test_seek_past_media(self):
        mvhd = bytes(12) + (1000).to_bytes(4, 'big') + (5012).to_bytes(4, 'big')
        data = box(b'mdat', bytes(65536)) + box(b'moov', box(b'free', b'') + box(b'mvhd', mvhd))
        self.assertAlmostEqual(self.read(data), 5.012)

    def test_large_header(self):
        mvhd = bytes([1]) + bytes(19) + (30000).to_bytes(4, 'big') + (750000).to_bytes(8, 'big')
        self.assertEqual(self.read(box(b'moov', box(b'mvhd', mvhd, True), True)), 25)

    def test_truncated_or_unknown(self):
        for data in (b'', b'not mp4!', bytes(8), box(b'moov', box(b'mvhd', bytes(12))),
                     box(b'moov', box(b'mvhd', bytes(15) + bytes([1, 255, 255, 255, 255]))),
                     box(b'moov', box(b'mvhd', bytes(20))), box(b'moov', bytes(20))[:-1]):
            self.assertEqual(self.read(data), 0)
