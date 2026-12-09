from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "导出"
BOOKS = ("计算机网络", "智能车", "项目漏洞")
APPENDIX_MARKERS = {
    "计算机网络": "外部链接只做了一次自动状态码检查",
    "智能车": "续写第4—6篇的集成复核",
    "项目漏洞": "最终净汉字：第1篇9488",
}
EXPECTED_SOURCE_COUNTS = {"计算机网络": 5, "智能车": 7, "项目漏洞": 4}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def main() -> int:
    quality_path = ROOT / "内容质量检查报告.json"
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    problems: list[str] = []
    if quality["source_files_found"] != 13 or quality["expected_source_files"] != 13:
        problems.append("正文源稿数量不是13/13")
    if quality["errors"] or quality["warnings"]:
        problems.append("内容质量检查仍有错误或警告")
    expected_totals = {"han_chars": 125853, "mermaid_diagrams": 45, "exercise_questions": 115}
    if quality.get("totals") != expected_totals:
        problems.append(f"内容汇总不等于已核定值：{quality.get('totals')} != {expected_totals}")

    books = []
    for book in BOOKS:
        pdf_path = EXPORT / f"{book}.pdf"
        verify_path = EXPORT / f"{book}.verify.json"
        build_path = EXPORT / f"{book}.build.json"
        preflight_path = EXPORT / f"{book}.preflight.json"
        missing = False
        for path in (pdf_path, verify_path, build_path, preflight_path):
            if not path.is_file():
                problems.append(f"缺少文件：{path}")
                missing = True
        if missing:
            continue
        verify = json.loads(verify_path.read_text(encoding="utf-8"))
        build = json.loads(build_path.read_text(encoding="utf-8"))
        preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
        if not verify.get("passed") or verify.get("errors"):
            problems.append(f"{book} PDF机验未通过：{verify.get('errors')}")
        if not build.get("passed") or build.get("errors"):
            problems.append(f"{book} 构建未通过：{build.get('errors')}")
        if not preflight.get("appendixIncluded"):
            problems.append(f"{book} 预检未包含编写与验证记录")
        if not verify.get("a4Portrait") or verify.get("pageLayout") != "/OneColumn":
            problems.append(f"{book} 不是A4纵向/OneColumn")
        raster = verify.get("raster", {})
        for key in ("textOverflow", "rightMarginOverflow", "shortPages"):
            if raster.get(key):
                problems.append(f"{book} {key}={raster[key]}")
        if verify.get("markdownLeaks") or verify.get("missingKeyText") or verify.get("formulaLeaks"):
            problems.append(f"{book} 存在Markdown泄漏、关键文字缺失或公式泄漏")

        sources = []
        expected_sources = build["expected"]["source_files"]
        if len(expected_sources) != EXPECTED_SOURCE_COUNTS[book]:
            problems.append(
                f"{book} 构建源稿数异常：{len(expected_sources)} != {EXPECTED_SOURCE_COUNTS[book]}"
            )
        for item in expected_sources:
            path = Path(item["path"])
            actual = sha256(path)
            fresh = actual == item["sha256"]
            sources.append({
                "path": str(path.relative_to(ROOT)),
                "preflightSha256": item["sha256"],
                "actualSha256": actual,
                "fresh": fresh,
            })
            if not fresh:
                problems.append(f"{book} 构建后源稿又变化：{path.name}")

        reader = PdfReader(pdf_path)
        tail_text = compact("\n".join((page.extract_text() or "") for page in reader.pages[-3:]))
        marker = APPENDIX_MARKERS[book]
        appendix_marker_found = compact(marker) in tail_text
        if not appendix_marker_found:
            problems.append(f"{book} PDF末3页未找到最新版附录标记：{marker}")
        books.append({
            "book": book,
            "pdf": str(pdf_path.relative_to(ROOT)),
            "pdfBytes": pdf_path.stat().st_size,
            "pdfSha256": sha256(pdf_path),
            "pages": len(reader.pages),
            "tocEntries": verify.get("tocEntries"),
            "bookmarks": verify.get("bookmarks"),
            "externalLinks": verify.get("externalLinks"),
            "internalLinks": verify.get("internalLinks"),
            "formulas": verify.get("formulas"),
            "sourceFresh": all(item["fresh"] for item in sources),
            "appendixIncluded": preflight.get("appendixIncluded"),
            "appendixMarker": marker,
            "appendixMarkerFound": appendix_marker_found,
            "verifyPassed": verify.get("passed"),
            "buildPassed": build.get("passed"),
            "rasterSamples": raster.get("samples", []),
            "shortPages": raster.get("shortPages", []),
            "buildWarnings": build.get("warnings", []),
            "sourceFiles": sources,
        })

    result = {
        "checkedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "contentTotals": quality.get("totals"),
        "contentErrors": quality["errors"],
        "contentWarnings": quality["warnings"],
        "books": books,
        "problems": problems,
        "passed": not problems and len(books) == 3,
    }
    output = ROOT / "最终验收报告.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"passed={result['passed']} books={len(books)}/3 problems={len(problems)}")
    for book in books:
        print(f"{book['book']}: pages={book['pages']} sourceFresh={book['sourceFresh']} appendix={book['appendixMarkerFound']} pdf={book['pdfSha256']}")
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print(f"report={output}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
