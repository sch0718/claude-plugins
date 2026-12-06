"""pm.py 시험: uv run -q --with pillow python3 -m unittest discover -s plugins/panel-motion/tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import pm  # noqa: E402

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    Image = None


def panel(**kw):
    p = {"id": "p01", "img": "art/p01.png", "hold": 3000, "motions": ["a", "b", "c", "d"],
         "lines": [{"t": 500, "ms": 1500, "who": "A", "text": "안녕"}],
         "seq": [[0, 0, 0], ["flap", 1, 2, 500, 2000], [3, 2200, 800], [4, 2600, 300]]}
    p.update(kw)
    return p


class SeqTest(unittest.TestCase):
    def test_flap_alternates_inside_window(self):
        out = pm.expand([["flap", 1, 2, 500, 1000]])
        self.assertEqual([f for f, _, _ in out], [1, 2, 1])
        self.assertTrue(all(500 <= t < 1000 for _, t, _ in out))

    def test_pick_hard_cut_and_fade(self):
        seq = [[0, 0, 0], [1, 100, 0], [2, 200, 100]]
        self.assertEqual(pm.pick(seq, 50), (0, 0, 1.0))
        self.assertEqual(pm.pick(seq, 150), (0, 1, 1.0))
        self.assertEqual(pm.pick(seq, 250), (1, 2, 0.5))
        self.assertEqual(pm.pick(seq, 400), (1, 2, 1.0))

    def test_pick_overlapping_fades_do_not_jump(self):
        seq = [[0, 0, 0], [4, 1000, 1500], [2, 1800, 1000]]
        self.assertEqual(pm.pick(seq, 2499)[0], pm.pick(seq, 2500)[0])

    def test_panel_ms_uses_longer_voice(self):
        p = panel()
        self.assertEqual(pm.panel_ms(p), 3000)
        self.assertEqual(pm.panel_ms(p, {0: 4000}), 4500)


class CheckTest(unittest.TestCase):
    def test_good_panel_has_no_errors(self):
        errors, warns = pm.check({"panels": [panel()]})
        self.assertEqual(errors, [])
        self.assertEqual(warns, [])

    def test_errors_and_warnings(self):
        bad = panel(motions=["a"], seq=[[1, 900, 0], [5, 100, 0], ["flap", 2, 3, 2500, 2900]])
        errors, warns = pm.check({"panels": [bad]})
        self.assertTrue(any("motions" in e for e in errors))
        self.assertTrue(any("0~4" in e for e in errors))
        self.assertTrue(any("순서" in e for e in errors))
        self.assertTrue(any("flap" in w for w in warns))

    def test_short_flash_warning(self):
        p = panel(seq=[[0, 0, 0], [1, 500, 0], [2, 600, 0], [3, 2000, 0], [4, 2500, 0], [0, 2700, 0]])
        _, warns = pm.check({"panels": [p]})
        self.assertTrue(any("100ms만" in w for w in warns))


@unittest.skipIf(Image is None or not shutil.which("ffmpeg"), "Pillow·ffmpeg 필요")
class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.work, "art"))
        os.makedirs(os.path.join(self.work, "voice"))
        Image.new("RGB", (300, 200), "navy").save(os.path.join(self.work, "art", "p01.png"))
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
                        os.path.join(self.work, "voice", "p01-1.wav")], check=True)
        p = panel()
        p["lines"][0]["voice"] = "voice/p01-1.wav"
        json.dump({"panels": [p]}, open(os.path.join(self.work, "panels.json"), "w"))
        self.assertEqual(pm.main(["draw", self.work, "--dry-run"]), 0)
        d = pm.panel_dir(self.work, "p01")
        for i, c in enumerate(["red", "green", "yellow", "white"], 1):
            im = Image.open(os.path.join(d, "base.png")).copy()
            ImageDraw.Draw(im).rectangle((100, 60, 200, 140), fill=c)
            im.save(os.path.join(d, f"f{i}.png"))

    def tearDown(self):
        shutil.rmtree(self.work)

    def test_dry_run_writes_prompts(self):
        txt = open(os.path.join(pm.panel_dir(self.work, "p01"), "f1.txt")).read()
        self.assertIn("MOTION FOR THIS FRAME: a Keep the exact same", txt)

    def test_redo_moves_old_frame(self):
        self.assertEqual(pm.main(["draw", self.work, "--redo", "p01:2", "--dry-run"]), 0)
        self.assertFalse(os.path.exists(os.path.join(pm.panel_dir(self.work, "p01"), "f2.png")))
        self.assertTrue(os.path.exists(os.path.join(self.work, "rejected", "p01-f2-r1.png")))

    def test_stale_lock_is_cleared(self):
        os.makedirs(os.path.join(self.work, "logs"), exist_ok=True)
        open(os.path.join(self.work, "logs", "draw.lock"), "w").write("999999")
        self.assertFalse(pm.drawing(self.work))
        self.assertFalse(os.path.exists(os.path.join(self.work, "logs", "draw.lock")))

    def test_paste_restores_region(self):
        self.assertEqual(pm.main(["paste", self.work, "p01", "1", "--box", "0,0,299,199", "--blur", "0"]), 0)
        f1 = Image.open(os.path.join(pm.panel_dir(self.work, "p01"), "f1.png"))
        self.assertEqual(f1.getpixel((150, 100)), (0, 0, 128))

    def test_export_and_video(self):
        self.assertEqual(pm.main(["export", self.work, "--webp", os.path.join(self.work, "webp")]), 0)
        live = json.load(open(os.path.join(self.work, "out", "live.json")))
        self.assertEqual(live["panels"][0]["frames"][0], "art/p01.png")
        self.assertEqual(len(live["panels"][0]["frames"]), 5)
        self.assertEqual(pm.main(["sheet", self.work]), 0)
        self.assertEqual(pm.main(["video", self.work, "--size", "320x240", "--fps", "10"]), 0)
        out = os.path.join(self.work, "out", "video.mp4")
        self.assertAlmostEqual(pm.probe_ms(out) / 1000, 3.4, delta=0.2)
        self.assertIn("안녕", open(os.path.join(self.work, "out", "video.srt"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
