"""Standard-library tests of the storage envelope. No desktop or codec required."""
import base64
from unittest.mock import patch
import struct
import sys
import unittest
import zlib

from ankiforge_ai.agent.images import ImageError, MAX_BYTES, normalize_image, png_bytes


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def png(width=1, height=1, color=2, raw=b"\x00\x04\x40\xff", metadata=b""):
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + metadata +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def encoded(data):
    return base64.b64encode(data).decode("ascii")


class Storage(unittest.TestCase):
    def test_legacy_rgb_and_rgba_bytes_do_not_change(self):
        for data in (png(), png(color=6, raw=b"\x00\x01\x02\x03\x80")):
            self.assertEqual(png_bytes(encoded(data)), data)

    def test_excessive_pixel_or_transport_budget_before_decode(self):
        for value in (encoded(png(width=8193)), encoded(png(width=4000, height=2001)),
                      encoded(png(width=0)), encoded(b"a" * (MAX_BYTES + 1))):
            for fn in (png_bytes, normalize_image):
                with self.assertRaisesRegex(ImageError, "像素|MiB"):
                    fn(value)

    def test_unsupported_transport_and_corruption(self):
        data = png()
        for value in (None, 10, "中文", "file:///private", encoded(b"<svg/>"),
                      encoded(data[:-1]), encoded(data + b"payload"), encoded(data[:-3] + b"bad"),
                      encoded(png(metadata=chunk(b"acTL", b"\0" * 8)))):
            for fn in (png_bytes, normalize_image):
                with self.assertRaises(ImageError):
                    fn(value)

    def test_storage_rejects_extra_metadata_filters_and_inflation(self):
        for data in (png(raw=b"\x05\x00\x00\x00"), png(raw=b"\x00" * 100000),
                     png(metadata=chunk(b"tEXt", b"private\x00data")), png(color=0)):
            with self.assertRaises(ImageError):
                png_bytes(encoded(data))

    def test_missing_host_codec_is_an_explicit_error(self):
        with patch.dict(sys.modules, {"PyQt6.QtCore": None}):
            with self.assertRaisesRegex(ImageError, "Qt"):
                normalize_image(encoded(png()))
