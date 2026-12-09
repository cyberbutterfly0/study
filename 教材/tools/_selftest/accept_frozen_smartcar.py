"""Read-only acceptance of the frozen six-chapter smart-car build.

This deliberately does not run or rewrite the shared three-book acceptance ledger.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from pypdf import PdfReader

SELFTEST = Path(__file__).resolve().parent
ROOT = SELFTEST.parents[1]
EXPORT = ROOT / "导出"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    pdf_path = EXPORT / "智能车.pdf"
    docx_path = EXPORT / "智能车.docx"
    build = json.loads((EXPORT / "智能车.build.json").read_text(encoding="utf-8"))
    verify = json.loads((EXPORT / "智能车.verify.json").read_text(encoding="utf-8"))
    preflight = json.loads((EXPORT / "智能车.preflight.json").read_text(encoding="utf-8"))
    entries = build["expected"]["source_files"]
    names = [Path(item["path"]).name for item in entries]
    chapter_numbers = [int(match.group(1)) for name in names if (match := re.match(r"第(\d+)篇-", name))]
    sources = []
    for item in entries:
        path = Path(item["path"])
        actual = sha256(path)
        sources.append({
            "path": str(path.relative_to(ROOT)),
            "buildSha256": item["sha256"],
            "actualSha256": actual,
            "fresh": actual == item["sha256"],
        })
    reader = PdfReader(str(pdf_path))
    pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    raster = verify.get("raster", {})
    checks = {
        "buildPassed": build.get("passed") is True and not build.get("errors"),
        "verifyPassed": verify.get("passed") is True and not verify.get("errors"),
        "sixChaptersInOrder": chapter_numbers == [1, 2, 3, 4, 5, 6],
        "appendixLast": names[-1:] == ["编写与验证记录.md"] and len(names) == 7,
        "appendixIncluded": preflight.get("appendixIncluded") is True,
        "sourceFresh": all(item["fresh"] for item in sources),
        "a4OneColumn": verify.get("a4Portrait") is True and verify.get("pageLayout") == "/OneColumn",
        "noOverflowOrShortPages": not any(raster.get(key) for key in ("textOverflow", "rightMarginOverflow", "shortPages")),
        "noLeaksOrMissingText": not any(verify.get(key) for key in ("markdownLeaks", "missingKeyText", "formulaLeaks")),
        "etaVisible": "η" in pdf_text,
        "mermaid22": len(build["render"]["mermaid"]) == 22,
    }
    report = {
        "book": "智能车",
        "pages": verify["pages"],
        "pdfSha256": sha256(pdf_path),
        "docxSha256": sha256(docx_path),
        "bookmarks": verify["bookmarks"],
        "tocEntries": verify["tocEntries"],
        "externalLinks": verify["externalLinks"],
        "internalLinks": verify["internalLinks"],
        "formulas": verify["formulas"],
        "mermaid": len(build["render"]["mermaid"]),
        "tables": build["render"]["tables"],
        "codeBlocks": build["render"]["code_blocks"],
        "buildWarnings": build.get("warnings", []),
        "verifyWarnings": verify.get("warnings", []),
        "raster": {key: raster.get(key) for key in ("textOverflow", "rightMarginOverflow", "shortPages")},
        "checks": checks,
        "sources": sources,
        "passed": all(checks.values()),
    }
    output = SELFTEST / "智能车六篇-final-acceptance.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
