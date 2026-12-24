"""Temporary in-memory copies only. No test waveform is synthesized or played."""

import base64
import io
import json
import sys
import unittest
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "intake/shevelev/owner"))
import edge_audit as ea


class MaskEdges(unittest.TestCase):
    def test_silent_preview(self):
        # A zero-filled byte buffer exercises absence of both signal and RMS.
        f = io.BytesIO()
        with wave.open(f, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(bytes(32 * 60))
        r = {
            "code": "TEST",
            "masks": [[20, 40]],
            "bounds": [[0, 60]],
            "turns": [],
            "findings": [
                {"located_elsewhere": False, "span": [20, 40], "reason": "test"}
            ],
        }
        item = {
            "title": "TEST",
            "a": 20,
            "b": 40,
            "left": 0,
            "right": 60,
            "masks": r["masks"],
            "preview": base64.b64encode(f.getvalue()).decode(),
        }
        y = ea.decode(f.getvalue())
        p = ea.preview(item, r, [21, 39], y)
        self.assertTrue(p["all_zero"])
        self.assertEqual(p["mask_nonzero"], 0)
        self.assertIsNone(p["left"]["rms_dbfs"])
        row, pairs = ea.scan(r, y)
        self.assertEqual(row["no_signal"], 2)
        self.assertEqual(pairs[0]["after"]["state"], "all_zero")

    def test_file_edges_neighbour_and_edit(self):
        r = {
            "code": "TEST",
            "bounds": [[0, 20], [20, 70]],
            "turns": [],
            "masks": [[0, 5], [25, 30], [37, 70]],
        }
        row, edges = ea.scan(r, np.zeros(70 * 16, dtype="<i2"))
        self.assertEqual(row["no_interval"], 2)
        self.assertEqual(edges[0]["before"]["stop"], "file_start")
        self.assertEqual(edges[-1]["after"]["stop"], "file_end")
        self.assertEqual(edges[1]["before"]["span"], [20, 25])
        self.assertEqual(edges[1]["before"]["stop"], "edit")
        self.assertEqual(edges[1]["after"]["span"], [30, 37])
        self.assertEqual(edges[1]["after"]["stop"], "next_mask")
        self.assertEqual(list(ea.subtract(30, 40, r["masks"])), [[30, 37]])

    def test_no_timing_bridge(self):
        r = {
            "bounds": [[0, 100], [100, 200]],
            "masks": [[30, 50], [110, 130]],
            "analysis": {"exclude_intervals": [[40, 60]]},
            "excluded": False,
        }
        windows = ea.time_windows(r)
        self.assertTrue(ea.same_window(windows, 0, 30))
        for a, b in [
            (21, 62),
            (30, 50),
            (52, 56),
            (99, 101),
            (105, 135),
            (115, 116),
            (151, 151),
        ]:
            self.assertFalse(ea.same_window(windows, a, b))
        r["excluded"] = True
        self.assertEqual(ea.time_windows(r), [])

    def test_bad_map_or_corrupt_sample(self):
        src = np.zeros(160, dtype="<i2")
        for masks in ([[2, 11]], [[7, 6]], [[4, 7], [5, 8]]):
            with self.assertRaises(ValueError):
                ea.check_pcm(src, src, masks)
        # Flip a bit only in memory. Never serialize the corrupted buffer.
        for i, reason in [(32, "nonzero mask"), (64, "outside differs")]:
            damaged = src.copy()
            damaged[i] ^= 1
            with self.assertRaisesRegex(ValueError, reason):
                ea.check_pcm(damaged, src, [[2, 4]])

    def test_rank_with_missing_sides(self):
        rows = [
            ea.scan(
                {"code": str(n), "bounds": [[0, 10]], "masks": m, "turns": []},
                np.zeros(160, dtype="<i2"),
            )[0]
            for n, m in enumerate([[], [[0, 5]], [[1, 4], [6, 9]]])
        ]
        a, b, c = ea.rank(rows)
        self.assertEqual([a["code"], b["code"], c["code"]], ["2", "1", "0"])
        self.assertEqual(b["length_rank"], 1)
        self.assertIsNone(c["context_rank"])

    @unittest.skipUnless(
        (ea.DEST / "Report.html").is_file(), "requires private owner release"
    )
    def test_ordinary_and_adjacent_real_context(self):
        _, items = ea.extract((ea.DEST / "Report.html").read_bytes())
        for code, remaining in [("T00", 2600), ("T01", 2580), ("T07", 2050)]:
            r = json.loads((ea.OUT / code / "record.json").read_bytes())
            y = ea.decode((ea.OUT / code / "candidate.wav").read_bytes()).copy()
            item = items[code]
            start, end = item["a"], item["b"]
            p = ea.preview(item, r, None, y)
            self.assertFalse(p["all_zero"])
            self.assertEqual(p["right"]["ms"], remaining)
            idx = r["masks"].index([start, end])
            left = ea.side_info(r, y, idx, True)
            right = ea.side_info(r, y, idx, False)
            self.assertEqual(left["state"], "context")
            self.assertGreater(left["ms"], 2600)
            self.assertGreater(right["nonzero"], 0)
            self.assertEqual(right["span"][0], end)
            if code == "T07":
                self.assertEqual(right["span"][1], r["masks"][idx + 1][0])
            # Simulate damaged preview without changing the report or source.
            changed = bytearray(base64.b64decode(item["preview"]))
            changed[-1] ^= 1
            with self.assertRaisesRegex(ValueError, "embedded PCM mismatch"):
                ea.preview(dict(item, preview=base64.b64encode(changed)), r, None, y)


if __name__ == "__main__":
    unittest.main()
