"""End-to-end checks on real Java failures. Always offline. Run explicitly as a script."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Examples(unittest.TestCase):
    def reduce(self, folder, filename, source=None, budget=120):
        demo = ROOT / "examples" / folder
        oracle = demo / "check.sh"
        with tempfile.TemporaryDirectory() as tmp:
            if source is None:
                test = demo / filename
            else:
                test = Path(tmp) / filename
                test.write_text(source)
            original = test.read_bytes()
            result = Path(tmp) / "out" / filename
            subprocess.run([str(ROOT / "shrinklab"), str(test), "--oracle", str(oracle),
                            "--timeout", "30", "--max-checks", str(budget), "-o", str(result)], check=True, timeout=300)
            self.assertEqual(test.read_bytes(), original)
            self.assertLess(result.stat().st_size, len(original))
            subprocess.run([str(oracle), str(result)], check=True, timeout=30,
                           stdout=subprocess.DEVNULL)
            return result.read_text()

    def test_binary_search(self):
        reduced = self.reduce("array", "SearchTest.java")
        self.assertRegex(reduced, r"\{\s*0,\s*0\s*\}")
        self.assertIn("Search.verify(data, 0)", reduced)

    def test_flow_slice_in_one_candidate(self):
        reduced = self.reduce("array", "FlowTest.java", budget=1)
        for needed in ("alias[0]", "alias[1]", "step = 3", "step = 5", "key += step"):
            self.assertIn(needed, reduced)
        for noise in ("histogram", "stats", "checksum"):
            self.assertNotIn(noise, reduced)

    def test_cross_method_booking(self):
        reduced = self.reduce("semantic", "BookingCallsTest.java", budget=3)
        for expected in ("early = 555", "late = 630", "start = early", "handoff = late"):
            self.assertIn(expected, reduced)
        for dead in ("select(", "slot(", "minutes(", "backup"):
            self.assertNotIn(dead, reduced)

    def test_map_sequence(self):
        reduced = self.reduce("map", "MapTest.java")
        self.assertEqual(reduced.count("map.put("), 2)
        self.assertEqual(reduced.count("map.remove("), 1)

    def test_adjacent_keys(self):
        reduced = self.reduce("map", "MapTest.java", """public class MapTest {
    public static void main(String[] args) {
        TinyMap map = new TinyMap();
        map.put(106, "melon");
        map.put(105, "lime");
        map.remove(105);
        map.checkAgainstReference();
    }
}
""")
        self.assertIn('map.put(1, "melon")', reduced)
        self.assertIn('map.put(0, "lime")', reduced)
        self.assertIn("map.remove(0)", reduced)

    @unittest.skipUnless(os.getenv("SA_HANDOUT"), "set SA_HANDOUT to enable B1")
    def test_b1_depth(self):
        reduced = self.reduce("lab", "DeepChain.java")
        self.assertIn("step5(x)", reduced)
        self.assertIn("Benchmark.reach(1)", reduced)
        self.assertNotIn("Benchmark.reach(2)", reduced)


if __name__ == "__main__":
    unittest.main(verbosity=2)
