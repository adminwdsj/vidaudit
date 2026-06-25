from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.skill_router import route_skill


class SkillRouterTest(unittest.TestCase):
    def test_maizen_keywords_hit_maizen_skill(self):
        result = route_skill(
            title="JJ and Mikey Found a SECRET STAIRS",
            channel="Maizen",
            text_preview="JJ 和 Mikey 发现了一个神秘楼梯，上面写着不要上来。",
            duration=600,
        )
        self.assertEqual(result["skill_id"], "minecraft.解说.maizen")
        self.assertIn(result["confidence"], {"high", "medium", "fallback"})


if __name__ == "__main__":
    unittest.main()
