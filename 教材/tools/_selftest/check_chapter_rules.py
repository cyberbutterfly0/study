"""Rule-only regression for the six-part smart-car book; never exports a book."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT.parent
sys.path.insert(0, str(TOOLS))

from build_books import (  # noqa: E402
    Book,
    EXPECTED_CHAPTER_COUNTS,
    discover_files,
    source_validation_errors,
)

report: dict[str, object] = {"passed": False, "checks": []}


def check(name: str, condition: bool, detail: str = "") -> None:
    report["checks"].append({"name": name, "passed": condition, "detail": detail})
    if not condition:
        raise AssertionError(f"{name}: {detail}")


try:
    check("smart-car expected count is six", EXPECTED_CHAPTER_COUNTS["02-智能车"] == 6)
    check("network count unchanged", EXPECTED_CHAPTER_COUNTS["01-计算机网络"] == 4)
    check("security count unchanged", EXPECTED_CHAPTER_COUNTS["03-项目漏洞"] == 3)

    with tempfile.TemporaryDirectory(prefix="chapter-rules-", dir=ROOT) as temporary:
        source = Path(temporary)
        names = [f"第{number}篇-规则自检{number}.md" for number in range(1, 7)]
        for name in names:
            (source / name).write_text(f"# {name[:-3]}\n\n仅用于规则自检。\n", encoding="utf-8")
        (source / "编写与验证记录.md").write_text("# 唯一验证记录\n", encoding="utf-8")
        # Non-chapter notes and appendix drafts must not become extra book inputs.
        (source / "README.md").write_text("not a chapter\n", encoding="utf-8")
        (source / "编写与验证记录-草稿.md").write_text("not the appendix\n", encoding="utf-8")

        files = discover_files(source)
        chapters = [path for path in files if path.name.startswith("第")]
        appendices = [path for path in files if path.name == "编写与验证记录.md"]
        check("all six chapters discovered in numeric order", [p.name for p in chapters] == names,
              repr([p.name for p in files]))
        check("exactly one canonical appendix included", len(appendices) == 1,
              repr([p.name for p in files]))
        check("appendix is the final input", files[-1].name == "编写与验证记录.md")
        check("appendix draft is not silently included", all(p.name != "编写与验证记录-草稿.md" for p in files))

        book = Book("02-智能车", "智能车", source, files, "test", "2026-12-09")
        check("complete six-part fixture passes source validation", source_validation_errors(book) == [],
              repr(source_validation_errors(book)))

        (source / names[-1]).unlink()
        incomplete = Book("02-智能车", "智能车", source, discover_files(source), "test", "2026-12-09")
        errors = source_validation_errors(incomplete)
        check("missing sixth chapter is rejected", any("应有 6 篇正文" in error for error in errors), repr(errors))

        (source / names[-1]).write_text("# 第6篇-规则自检6\n", encoding="utf-8")
        (source / "编写与验证记录.md").unlink()
        no_appendix = Book("02-智能车", "智能车", source, discover_files(source), "test", "2026-12-09")
        errors = source_validation_errors(no_appendix)
        check("missing canonical appendix is rejected", any("缺少" in error and "编写与验证记录.md" in error for error in errors), repr(errors))

    report["passed"] = True
except Exception as exc:  # keep a machine-readable failure report for the lead
    report["error"] = str(exc)

output = ROOT / "chapter-rules.json"
output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
raise SystemExit(0 if report["passed"] else 1)
