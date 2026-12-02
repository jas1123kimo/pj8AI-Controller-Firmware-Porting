"""Run the controller firmware porting demo."""

import argparse
import difflib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from advisor import advise
from porting import plan, read_spec
from verify import run_probe

ROOT = Path(__file__).resolve().parent


def summarize(changes, candidate):
    checks = candidate["checks"]
    for item in changes:
        field = item["field"]
        item["probe"] = checks.get(field)
        if item["action"] == "manual":
            item["outcome"] = "manual"
        else:
            item["outcome"] = "verified" if checks[field] else "failed"
    pending = {item["field"] for item in changes if item["outcome"] == "manual"}
    unexpected = [field for field, passed in checks.items() if not passed and field not in pending]
    return {
        "changed_fields": len(changes),
        "verified_edits": sum(item["outcome"] == "verified" for item in changes),
        "manual": sorted(pending),
        "unexpected_failures": unexpected,
    }


def markdown(report):
    totals = report["summary"]
    lines = [f"# {report['from']} → {report['to']}", "",
             f"自動修改且通過行為驗證：{totals['verified_edits']} / {totals['changed_fields']} 個差異欄位。", "",
             "## 規格差異、硬體變更與程式影響", ""]
    for item in report["changes"]:
        lines.append(f"- `{item['field']}` ({item['kind']})  `{item['before']}` → `{item['after']}`")
        if item["source"]:
            sites = ", ".join(str(n) for n in item["lines"])
            lines.append(f"  - 舊版程式位置：`{item['source']}` 第 {sites} 行。")
        lines.append(f"  - {item['reason']} 結果：{item['outcome']}。")
    lines.extend(["", "## 人工待辦", ""])
    lines.extend(f"- `{field}`" for field in totals["manual"])
    if not totals["manual"]:
        lines.append("無。")
    if report.get("model_notes"):
        lines.extend(["", "## 模型建議（待人工驗證）", ""])
        lines.extend(f"- `{field}`  {note}" for field, note in report["model_notes"].items())
    if totals["unexpected_failures"]:
        lines.extend(["", "## 非預期的回歸失敗", "", ", ".join(totals["unexpected_failures"])])
    return "\n".join(lines) + "\n"


def run(old_file, new_file, output, model=None):
    old, new = read_spec(old_file), read_spec(new_file)
    driver = ROOT / "firmware"
    source = (driver / "controller.cpp").read_text(encoding="utf-8")
    changes, candidate = plan(old, new, source)
    with tempfile.TemporaryDirectory() as work:
        scratch = Path(work)
        baseline = run_probe(driver, old, scratch / "v1")
        if not all(baseline["checks"].values()):
            raise ValueError("old driver failed baseline: " + str(baseline["checks"]))
        copy = scratch / "firmware"
        shutil.copytree(driver, copy)
        (copy / "controller.cpp").write_text(candidate, encoding="utf-8")
        target = run_probe(copy, new, scratch / "v2")
    summary = summarize(changes, target)
    report = {"from": old["name"], "to": new["name"], "changes": changes,
              "baseline": baseline, "candidate": target, "summary": summary}
    patch = difflib.unified_diff(source.splitlines(True), candidate.splitlines(True),
                                 "a/firmware/controller.cpp", "b/firmware/controller.cpp")
    if model:
        pending = [item for item in changes if item["action"] == "manual"]
        try:
            report["model_notes"] = advise(model, pending, source)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report["model_error"] = str(exc)
            print(f"Model review unavailable: {exc}", file=sys.stderr)
    output.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=output))
    (run_dir / "port.patch").write_text("".join(patch), encoding="utf-8")
    (run_dir / "trace.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    (run_dir / "report.md").write_text(markdown(report), encoding="utf-8")
    return run_dir, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", type=Path, default=ROOT / "specs/v1.json")
    parser.add_argument("--new", type=Path, default=ROOT / "specs/v2.json")
    parser.add_argument("--out", type=Path, default=ROOT / "output")
    parser.add_argument("--model", help="OpenAI model for manual review notes (requires OPENAI_API_KEY)")
    parser.add_argument("--strict", action="store_true", help="exit 2 if human review remains")
    args = parser.parse_args()
    try:
        folder, summary = run(args.old, args.new, args.out, args.model)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Porting failed: {exc}", file=sys.stderr)
        return 1
    print(f"Verified edits: {summary['verified_edits']}/{summary['changed_fields']}")
    print("Manual review:", ", ".join(summary["manual"]) or "none")
    print("Report:", folder / "report.md")
    if summary["unexpected_failures"]:
        print("Regression failures:", ", ".join(summary["unexpected_failures"]), file=sys.stderr)
        return 1
    return 2 if args.strict and summary["manual"] else 0


if __name__ == "__main__":
    sys.exit(main())
