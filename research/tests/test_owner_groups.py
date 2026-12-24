"""Проверка графа S2 без звука, текстов и формирования обучающих наборов."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.intake.shevelev.owner import groups


class OwnerGroupsTest(unittest.TestCase):
    def test_snapshot(self):
        data = groups.build()
        self.assertFalse(data["protected_test"])
        sh, ib = data["SH"], data["IB"]
        counts = {k: v["count"] for k, v in sh["summary"]["profiles"].items()}
        self.assertEqual(counts, {
            "episode": 42, "media": 42, "campaign": 33, "actor": 26,
            "publication": 10, "presenter_scenario": 1,
        })
        self.assertEqual(sh["summary"]["coverage"]["client_id"]["unknown"], 47)
        self.assertEqual(sh["summary"]["segments"], 60)
        self.assertEqual(sh["summary"]["contexts"], 1)
        self.assertEqual(ib["summary"]["profiles"]["campaign"]["sizes"], [5])
        for source, contacts in ((sh, 47), (ib, 5)):
            for step, components in source["components"].items():
                codes = [c for component in components for c in component]
                self.assertCountEqual(codes, source["records"].keys())
                sizes = source["summary"]["profiles"][step]["sizes"]
                self.assertEqual(sum(sizes), contacts)

    def test_cross_role_and_missing_ids(self):
        rows = {
            c: dict.fromkeys(groups.KEYS, None) | {
                "kind": "calls", "case_group": c, "calibration": False,
                "recurring_presenter_id": "shared",
            }
            for c in "abcd"
        }
        rows["a"]["seller_id"] = rows["b"]["client_id"] = "person"
        rows["b"]["video_id"] = rows["c"]["video_id"] = "release"
        result = groups.diagnose(rows, {})["components"]
        self.assertEqual(result["actor"], [("a", "b"), ("c",), ("d",)])
        self.assertEqual(result["publication"], [("a", "b", "c"), ("d",)])
        self.assertEqual(result["presenter_scenario"], [("a", "b", "c", "d")])

    def test_no_touching_or_cross_release_overlap(self):
        def part(video, start, end, digest):
            return {
                "video_id": video, "sha256": digest * 64, "pcm_sha256": digest * 64,
                "segments": [{"source_s": [start, end], "pcm_sha256": digest * 64}],
            }

        rows = {
            "a": part("first", 0, 3, "a"),
            "b": part("first", 3, 5, "b"),
            "c": part("first", 1, 2, "c"),
            "d": part("other", 1, 3, "d"),
        }
        rows["d"]["segments"][0]["pcm_sha256"] = rows["b"]["pcm_sha256"]
        self.assertCountEqual(list(groups.media_edges(rows)), [
            ("source_overlap", {"a", "c"}), ("pcm", {"b", "d"}),
        ])

    def test_reject_inconsistent_manifests(self):
        raw = [(groups.ROOT / path).read_bytes() for path in groups.INPUTS]
        index = json.loads(raw[0])
        row = next(r for r in index["records"] if r["source_id"] == "SH")
        row["campaign_id"] = "unexpected"
        with self.assertRaises(ValueError):
            groups.sources([json.dumps(index), *raw[1:]])
        with self.assertRaises(ValueError):
            groups.sources([*raw[:3], raw[3] + raw[3].splitlines(keepends=True)[1]])

    def test_reproducible_and_check_is_read_only(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as out:
            path = Path(tmp) / "graph.json"
            with patch.object(groups, "OUTPUT", path), patch("sys.argv", ["groups"]):
                groups.main()
                before = path.read_bytes()
                groups.main()
                self.assertEqual(before, path.read_bytes())
                self.assertNotIn("call_id", out.getvalue())
                for code in json.loads(before)["SH"]["records"]:
                    self.assertNotIn(code, out.getvalue())
                with patch("sys.argv", ["groups", "--check"]):
                    groups.main()
                    path.write_bytes(b"{}")
                    with self.assertRaises(SystemExit):
                        groups.main()
                    self.assertEqual(path.read_bytes(), b"{}")


if __name__ == "__main__":
    unittest.main()
