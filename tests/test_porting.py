import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from advisor import advise
from main import ROOT, run, summarize
from porting import plan, read_spec

OLD = ROOT / "specs/v1.json"
NEW = ROOT / "specs/v2.json"
DRIVER = ROOT / "firmware/controller.cpp"


class PortingTests(unittest.TestCase):
    def test_complete_demo_and_apply_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, summary = run(OLD, NEW, Path(tmp))
            self.assertEqual(summary, {"changed_fields": 6, "verified_edits": 5,
                                       "manual": ["irq.ack"], "unexpected_failures": []})
            trace = json.loads((out / "trace.json").read_text())
            self.assertTrue(all(trace["baseline"]["checks"].values()))
            self.assertEqual(trace["candidate"]["trace"][0], "dma 16 1 32 4 36 4")
            self.assertEqual(trace["candidate"]["trace"][-1], "irq 3")
            self.assertFalse(trace["candidate"]["checks"]["irq.ack"])
            # Apply in a clean directory and compare the result with the verified candidate.
            copy = Path(tmp) / "checkout"
            (copy / "firmware").mkdir(parents=True)
            src = DRIVER.read_text()
            cpp = copy / "firmware/controller.cpp"
            cpp.write_text(src)
            subprocess.run(["git", "apply", str(out / "port.patch")], cwd=copy, check=True)
            _, expected = plan(read_spec(OLD), read_spec(NEW), src)
            self.assertEqual(cpp.read_text(), expected)

    def test_no_spec_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, summary = run(OLD, OLD, Path(tmp))
            self.assertEqual(summary["changed_fields"], 0)
            self.assertEqual((out / "port.patch").read_text(), "")
            self.assertFalse(summary["unexpected_failures"])
            self.assertFalse(summary["manual"])

    def test_custom_register_address_is_taken_from_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = json.loads(NEW.read_text())
            spec["registers"]["dma_length"] = 0x64
            target = Path(tmp) / "target.json"
            target.write_text(json.dumps(spec))
            out, _ = run(OLD, target, Path(tmp))
            trace = json.loads((out / "trace.json").read_text())
            self.assertIn("dma 16 1 100 4 36 4", trace["candidate"]["trace"])

    def test_unknown_added_or_removed_field_stays_visible(self):
        src = DRIVER.read_text()
        old, new = read_spec(OLD), read_spec(OLD)
        old["clock.divider"] = 2
        new["queue.depth"] = 8
        changes, result = plan(old, new, src)
        self.assertEqual([(c["kind"], c["action"]) for c in changes],
                         [("removed", "manual"), ("added", "manual")])
        self.assertEqual(result, src)

    def test_ambiguous_old_source_is_manual(self):
        old, new = read_spec(OLD), read_spec(OLD)
        new["dma.start_mask"] = 8
        source = DRIVER.read_text() + "constexpr std::uint32_t kStartMask = 0x1;\n"
        changes, result = plan(old, new, source)
        self.assertEqual(changes[0]["action"], "manual")
        self.assertEqual(source, result)

    def test_regression_in_unchanged_path_is_an_error(self):
        changes = [{"field": "irq.ack", "action": "manual"}]
        result = summarize(changes, {"checks": {"irq.ack": False, "ecc.engine": False}})
        self.assertEqual(result["unexpected_failures"], ["ecc.engine"])

    def test_strict_cli_returns_two_for_unresolved_irq(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = subprocess.run([sys.executable, str(ROOT / "main.py"), "--out", tmp, "--strict"],
                                 capture_output=True, text=True)
            self.assertEqual(cli.returncode, 2, cli.stderr)
            self.assertIn("Manual review: irq.ack", cli.stdout)

    def test_reject_overlapping_registers(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = json.loads(NEW.read_text())
            spec["registers"]["dma_control"] = spec["registers"]["dma_length"]
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(spec))
            with self.assertRaisesRegex(ValueError, "distinct"):
                read_spec(path)

    def test_model_advice_must_reference_pending_fields(self):
        for key in ("irq.ack", "made.up"):
            response = SimpleNamespace(output_text=json.dumps({key: "Check the IRQ mask."}))
            with self.subTest(key=key), patch("advisor.create_response", return_value=response):
                if key == "irq.ack":
                    self.assertIn(key, advise("test", [{"field": key}], ""))
                else:
                    with self.assertRaises(ValueError):
                        advise("test", [{"field": "irq.ack"}], "")


if __name__ == "__main__":
    unittest.main()
