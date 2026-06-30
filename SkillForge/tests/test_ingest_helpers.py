from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.ingest import find_local_sidecar_text


class IngestHelpersTest(unittest.TestCase):
    def test_find_local_sidecar_text_prefers_same_stem_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            video = tmp_path / "demo.mp4"
            sidecar = tmp_path / "demo.txt"
            video.write_bytes(b"video")
            sidecar.write_text("hello", encoding="utf-8")

            found = find_local_sidecar_text(str(video))
            self.assertEqual(found, sidecar)


if __name__ == "__main__":
    unittest.main()
