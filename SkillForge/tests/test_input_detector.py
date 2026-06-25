from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.input_detector import detect_input


class InputDetectorTest(unittest.TestCase):
    def test_detects_uploaded_file_types_by_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            script = tmp_path / "demo.md"
            image = tmp_path / "cover.png"
            video = tmp_path / "clip.mp4"
            script.write_text("JJ and Mikey", encoding="utf-8")
            image.write_bytes(b"fake-image")
            video.write_bytes(b"fake-video")

            self.assertEqual(detect_input(str(script))["type"], "script_file")
            self.assertEqual(detect_input(str(image))["type"], "image_file")
            self.assertEqual(detect_input(str(video))["type"], "video_file")


if __name__ == "__main__":
    unittest.main()
