"""Collect compact evidence from final build/verify reports without changing books."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "导出"
BOOKS = ("计算机网络", "智能车", "项目漏洞")


def main() -> None:
    result = []
    for name in BOOKS:
        build = json.loads((OUT / f"{name}.build.json").read_text(encoding="utf-8"))
        verify = json.loads((OUT / f"{name}.verify.json").read_text(encoding="utf-8"))
        sources = []
        stale = []
        for source in build["expected"]["source_files"]:
            path = Path(source["path"])
            current_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
            fresh = current_sha256 == source["sha256"]
            if not fresh:
                stale.append(f"源文件在构建后发生变化：{path.name}")
            sources.append({"path": str(path), "bytes": path.stat().st_size,
                            "sha256": source["sha256"], "currentSha256": current_sha256,
                            "fresh": fresh})
        record = build["expected"]["source_files"][-1]
        appendix_heads = [h for h in build["expected"]["headings"] if h.get("source") == "编写与验证记录.md"]
        source_fresh = not stale
        errors = list(dict.fromkeys(build["errors"] + verify["errors"] + stale))
        result.append({
            "book": name,
            "ident": build["ident"],
            "passed": build["passed"] and verify["passed"] and source_fresh,
            "errors": errors,
            "warnings": list(dict.fromkeys(build["warnings"] + verify["warnings"])),
            "sourceFresh": source_fresh,
            "sourceFiles": sources,
            "sourceFileCount": len(sources),
            "chapterCount": sum(Path(s["path"]).name.startswith("第") for s in sources),
            "appendixSha256": record["sha256"],
            "appendixCurrentSha256": sources[-1]["currentSha256"],
            "appendixFresh": sources[-1]["fresh"],
            "appendixHeadings": len(appendix_heads),
            "docx": {"path": build["docx"], "bytes": Path(build["docx"]).stat().st_size,
                     "pages": build["word"]["pages"]},
            "pdf": {"path": build["pdf"], "bytes": verify["bytes"], "pages": verify["pages"]},
            "toc": {"page": verify["tocPage"], "entries": verify["tocEntries"],
                    "docxField": verify["docx"]["tocField"], "updatedFields": build["word"]["updatedFields"]},
            "bookmarks": verify["bookmarks"],
            "links": {"external": verify["externalLinks"], "internal": verify["internalLinks"]},
            "mermaid": {"count": len(build["render"]["mermaid"]),
                        "browser": sorted({m["browser"] for m in build["render"]["mermaid"]}),
                        "warnings": [w for m in build["render"]["mermaid"] for w in m["warnings"]]},
            "formulas": {"expected": build["expected"]["formulas"], "verified": verify["formulas"],
                         "leaks": verify["formulaLeaks"]},
            "layout": {"a4Portrait": verify["a4Portrait"], "pageLayout": verify["pageLayout"],
                       "rightMarginOverflow": verify["raster"]["rightMarginOverflow"],
                       "textOverflow": verify["raster"]["textOverflow"],
                       "shortPages": verify["raster"]["shortPages"]},
            "samples": verify["raster"]["samples"],
            "markdownLeaks": verify["markdownLeaks"],
            "missingKeyText": verify["missingKeyText"],
            "fitzErrors": verify["fitzErrors"],
            "repeatHeaders": verify["docx"]["repeatHeaders"],
            "cantSplit": verify["docx"]["cantSplit"],
        })
    destination = ROOT / "tools" / "_selftest" / "formal-summary.json"
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(destination)
    return result


if __name__ == "__main__":
    summaries = main()
    raise SystemExit(0 if all(item["passed"] for item in summaries) else 1)
