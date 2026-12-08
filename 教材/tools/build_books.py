"""Build one or all textbooks: Markdown -> DOCX -> Word-updated PDF -> verify.

No source chapter is modified. Run from any working directory.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

from docx_renderer import DocxRenderer, RenderOptions, ensure_update_fields, safe_filename
from mdlite import MarkdownError, parse_markdown
from mermaid_offline import MermaidError, compile_mermaid, find_browser
from pdf_verify import verify_pdf
from pypdf import PdfReader, PdfWriter


TOOLS_DIR = Path(__file__).resolve().parent
BOOKS_DIR = TOOLS_DIR.parent
WORKSPACE_DIR = BOOKS_DIR.parent
DEFAULT_OUTPUT = BOOKS_DIR / "导出"
BOOK_DEFS = {
    "01-计算机网络": "计算机网络",
    "02-智能车": "智能车",
    "03-项目漏洞": "项目漏洞",
}
EXPECTED_CHAPTER_COUNTS = {"01-计算机网络": 4, "02-智能车": 3, "03-项目漏洞": 3}


@dataclass
class Book:
    ident: str
    title: str
    source_dir: Path
    files: list[Path]
    version: str
    source_date: str


def natural_key(path: Path) -> list[Any]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.name)]


def discover_files(source_dir: Path, custom: bool = False) -> list[Path]:
    if not source_dir.is_dir():
        return []
    files = sorted((path for path in source_dir.glob("第*篇*.md")
                    if re.match(r"^第\d+篇(?:-|_|\.|\s)", path.name)), key=natural_key)
    if not custom:
        appendix = source_dir / "编写与验证记录.md"
        if appendix.is_file():
            files.append(appendix)
    if not files and custom:
        files = sorted((p for p in source_dir.glob("*.md") if p.name.lower() != "readme.md"), key=natural_key)
    return files


def source_validation_errors(book: Book) -> list[str]:
    if book.ident == "custom":
        return [] if book.files else ["自定义目录没有可构建的 Markdown。"]
    errors = []
    chapters = [path for path in book.files if re.match(r"^第\d+篇", path.name)]
    expected = EXPECTED_CHAPTER_COUNTS[book.ident]
    if len(chapters) != expected:
        errors.append(f"{book.ident} 应有 {expected} 篇正文，实际发现 {len(chapters)} 篇：{[p.name for p in chapters]}")
    appendix = book.source_dir / "编写与验证记录.md"
    if not appendix.is_file():
        errors.append(f"缺少 {appendix}；正式版必须包含编写与验证记录。")
    return errors


def resolve_books(args) -> list[Book]:
    if args.source_dir:
        source_dir = args.source_dir.resolve()
        files = discover_files(source_dir, custom=True)
        documents = [parse_markdown(path) for path in files]
        metadata = merge_metadata(documents)
        title = args.title or metadata.get("title") or re.sub(r"^\d+-", "", source_dir.name)
        version, source_date = metadata_values(metadata, args)
        return [Book("custom", safe_filename(title), source_dir, files, version, source_date)]
    if args.all:
        idents = list(BOOK_DEFS)
    elif args.book:
        idents = []
        for query in args.book:
            matches = [key for key in BOOK_DEFS if query in {key, BOOK_DEFS[key]} or key.startswith(query + "-") or key.startswith(query)]
            if not matches:
                raise ValueError(f"未知 --book {query!r}；可用：{', '.join(BOOK_DEFS)}")
            for match in matches:
                if match not in idents:
                    idents.append(match)
    else:
        raise ValueError("请选择 --book <册名> 或 --all。")
    books = []
    for ident in idents:
        source_dir = BOOKS_DIR / ident
        files = discover_files(source_dir)
        documents = [parse_markdown(path) for path in files]
        metadata = merge_metadata(documents)
        title = args.title if args.title and len(idents) == 1 else metadata.get("title") or BOOK_DEFS[ident]
        version, source_date = metadata_values(metadata, args)
        books.append(Book(ident, title, source_dir, files, version, source_date))
    return books


def merge_metadata(documents) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for document in documents:
        for key in ("title", "version", "source_date", "source-date", "date"):
            value = document.metadata.get(key)
            if value not in (None, ""):
                normalized = str(value).strip()
                if key in result and result[key] != normalized:
                    raise ValueError(f"多份 Markdown 的 {key} 元数据冲突：{result[key]!r} vs {normalized!r}")
                result[key] = normalized
    if "source_date" not in result:
        result["source_date"] = result.get("source-date") or result.get("date")
    return result


def metadata_values(metadata: dict[str, Any], args) -> tuple[str, str]:
    version = str(args.version or metadata.get("version") or "v1.0").strip()
    source_date = str(args.source_date or metadata.get("source_date") or date.today().isoformat()).strip()
    if not version or len(version) > 60 or any(ord(c) < 32 for c in version):
        raise ValueError("--version 必须是非空、单行且不超过 60 字符的文本。")
    try:
        date.fromisoformat(source_date)
    except ValueError as exc:
        raise ValueError("--source-date 必须是 YYYY-MM-DD，例如 2026-12-09。") from exc
    return version, source_date


def detect_capabilities(explicit_browser: str | None = None, pymupdf_dirs: list[str] | None = None) -> dict[str, Any]:
    browser = find_browser(explicit_browser)
    mmdc = shutil.which("mmdc")
    node = shutil.which("node")
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    word_progid = False
    if powershell:
        result = subprocess.run([powershell, "-NoProfile", "-Command", "[bool][type]::GetTypeFromProgID('Word.Application')"],
                                capture_output=True, text=True, timeout=20)
        word_progid = result.stdout.strip().lower() == "true"
    node_version = None
    if node:
        try:
            node_version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            pass
    fitz_candidates = candidate_fitz_dirs(pymupdf_dirs)
    fitz_available = False
    fitz_detail = []
    for directory in fitz_candidates:
        if not directory:
            continue
        probe = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import fitz; print(fitz.__version__)", str(directory)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        fitz_detail.append({"directory": str(directory), "returncode": probe.returncode,
                            "detail": (probe.stdout or probe.stderr).strip()[-300:]})
        if probe.returncode == 0:
            fitz_available = True
    return {
        "python": sys.executable,
        "pythonVersion": sys.version.split()[0],
        "dependencies": {name: True for name in ("python-docx", "pypdf", "Pillow")},
        "wordProgID": word_progid,
        "powershell": powershell,
        "mmdc": mmdc,
        "node": node,
        "nodeVersion": node_version,
        "browser": str(browser) if browser else None,
        "mermaidRenderer": "built-in SVG subset + local Chrome/Edge PNG rasterizer",
        "pymupdfAvailable": fitz_available,
        "pymupdfProbes": fitz_detail,
    }


def candidate_fitz_dirs(explicit: list[str] | None = None) -> list[str]:
    values = list(explicit or [])
    if os.environ.get("PYMUPDF_DIR"):
        values.append(os.environ["PYMUPDF_DIR"])
    values += [str(BOOKS_DIR / "样张" / "页面对照" / "_renderer" / "lib"),
               str(TOOLS_DIR / ".pymupdf"), str(TOOLS_DIR / ".runtime" / "pymupdf"),
               str(WORKSPACE_DIR / "_tmp" / "pymupdf-runtime"), str(WORKSPACE_DIR / "_tmp" / "pymupdf")]
    return list(dict.fromkeys(values))


def preflight(book: Book, output_dir: Path, capabilities: dict[str, Any]) -> dict[str, Any]:
    report: dict[str, Any] = {
        "book": book.title, "sourceDir": str(book.source_dir), "sourceFiles": [],
        "version": book.version, "sourceDate": book.source_date,
        "headings": 0, "mermaid": [], "errors": source_validation_errors(book), "warnings": [], "capabilities": capabilities,
        "expectedChapters": EXPECTED_CHAPTER_COUNTS.get(book.ident),
        "actualChapters": sum(bool(re.match(r"^第\d+篇", path.name)) for path in book.files),
        "appendixIncluded": any(path.name == "编写与验证记录.md" for path in book.files),
    }
    if not book.files and not report["errors"]:
        report["errors"].append("未发现符合“第N篇-*.md”的篇章 Markdown；不等待写作代理，也不生成空书。")
    for path in book.files:
        try:
            document = parse_markdown(path)
            report["sourceFiles"].append({"path": str(path), "sha256": sha256(path), "blocks": len(document.blocks)})
            report["warnings"].extend(document.warnings)
            report["headings"] += sum(block.kind == "heading" for block in document.blocks)
            for block in document.blocks:
                if block.kind == "code" and block.language in {"mermaid", "mmd"}:
                    item = {"source": str(path), "line": block.line, "title": block.title}
                    try:
                        diagram = compile_mermaid(block.text)
                        item.update({"supported": True, "kind": diagram.kind, "canvas": [diagram.width, diagram.height],
                                     "warnings": diagram.warnings})
                    except MermaidError as exc:
                        item.update({"supported": False, "error": str(exc)})
                        report["errors"].append(f"{path}:{block.line} {exc}")
                    report["mermaid"].append(item)
        except (MarkdownError, ValueError, OSError) as exc:
            report["errors"].append(f"{path}: {exc}")
    if not capabilities["wordProgID"]:
        report["errors"].append("未检测到 Word.Application COM；无法更新真实目录/页码并导出 PDF。")
    if not capabilities["browser"] and report["mermaid"]:
        report["errors"].append("有 Mermaid 图但未找到 Chrome/Edge；不能静默按代码块处理。")
    if not capabilities["pymupdfAvailable"]:
        report["warnings"].append("未找到隔离 PyMuPDF：PDF 结构校验可运行，但 PNG 抽样将明确失败；可用 --pymupdf-dir 指向已有隔离包。")
    report["passed"] = not report["errors"]
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{safe_filename(book.title)}.preflight.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report"] = str(target)
    return report


def export_word(docx_path: Path, pdf_path: Path, report_path: Path, timeout: int = 300) -> dict[str, Any]:
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        raise RuntimeError("找不到 Windows PowerShell，无法调用本机 Word COM。")
    command = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(TOOLS_DIR / "word_export.ps1"),
               "-InputDocx", str(docx_path), "-OutputPdf", str(pdf_path), "-ReportJson", str(report_path)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Word COM 导出超时（{timeout} 秒）。请检查是否有 Word 对话框或残留 WINWORD 进程。") from exc
    if result.returncode != 0 or not pdf_path.is_file():
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"Word COM 导出失败：{detail[-1200:]}")
    return json.loads(report_path.read_text(encoding="utf-8-sig"))


def set_one_column(source: Path, destination: Path) -> None:
    reader = PdfReader(str(source), strict=False)
    writer = PdfWriter(clone_from=reader)
    writer.page_layout = "/OneColumn"
    with destination.open("wb") as handle:
        writer.write(handle)


def build_book(book: Book, args, capabilities: dict[str, Any]) -> dict[str, Any]:
    source_errors = source_validation_errors(book)
    if source_errors:
        raise ValueError("；".join(source_errors))
    if not book.files:
        raise ValueError(f"{book.source_dir} 没有可构建的篇章 Markdown。")
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_filename(book.title)
    docx_path = output_dir / f"{stem}.docx"
    pdf_path = output_dir / f"{stem}.pdf"
    work_dir = output_dir / ".build" / stem
    work_dir.mkdir(parents=True, exist_ok=True)
    building_docx = work_dir / f"{stem}.building.docx"
    building_pdf = work_dir / f"{stem}.raw.pdf"
    patched_pdf = work_dir / f"{stem}.onecolumn.pdf"
    documents = [parse_markdown(path) for path in book.files]
    renderer = DocxRenderer(RenderOptions(book.title, book.version, book.source_date, output_dir, args.browser))
    render_report = renderer.render(documents, building_docx)
    shutil.copyfile(building_docx, docx_path)
    word_report = export_word(building_docx, building_pdf, work_dir / "word-export.json", args.word_timeout)
    set_one_column(building_pdf, patched_pdf)
    shutil.copyfile(patched_pdf, pdf_path)
    # Save the DOCX after Word has updated its fields, not the pre-field copy.
    shutil.copyfile(building_docx, docx_path)
    ensure_update_fields(docx_path)
    expected = {
        "title": book.title, "version": book.version, "source_date": book.source_date,
        "headings": render_report["headings"], "external_links": render_report["external_links"],
        "formulas": render_report["formulas"],
        "source_files": [{"path": str(path), "sha256": sha256(path)} for path in book.files],
    }
    expect_path = work_dir / "expected.json"
    expect_path.write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path = output_dir / f"{stem}.verify.json"
    samples_dir = output_dir / f"{stem}_抽样页"
    verification = verify_pdf(pdf_path, report_path, expected, samples_dir, candidate_fitz_dirs(args.pymupdf_dir), docx_path)
    result = {
        "book": book.title, "ident": book.ident, "docx": str(docx_path), "pdf": str(pdf_path),
        "expected": expected, "render": render_report, "word": word_report,
        "verificationReport": str(report_path), "samplesDir": str(samples_dir),
        "capabilities": capabilities, "passed": verification["passed"],
        "errors": verification["errors"], "warnings": render_report["warnings"] + verification["warnings"],
    }
    build_report = output_dir / f"{stem}.build.json"
    build_report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["buildReport"] = str(build_report)
    return result


def verify_only(book: Book, args) -> dict[str, Any]:
    output_dir = args.output_dir.resolve()
    stem = safe_filename(book.title)
    build_path = output_dir / f"{stem}.build.json"
    if not build_path.is_file():
        raise FileNotFoundError(f"--verify-only 需要已有 {build_path}，先执行一次构建。")
    previous = json.loads(build_path.read_text(encoding="utf-8"))
    expected = previous["expected"]
    current_files = [{"path": str(path), "sha256": sha256(path)} for path in book.files]
    base_warnings = list(previous.get("render", {}).get("warnings", []))
    if current_files != expected.get("source_files"):
        base_warnings.append("当前 Markdown 与上次构建哈希不同；本模式只验旧 PDF，不重构建。")
    pdf_path, docx_path = output_dir / f"{stem}.pdf", output_dir / f"{stem}.docx"
    if not pdf_path.is_file() or not docx_path.is_file():
        raise FileNotFoundError("PDF 或 DOCX 不存在，无法 --verify-only。")
    report_path = output_dir / f"{stem}.verify.json"
    verification = verify_pdf(pdf_path, report_path, expected, output_dir / f"{stem}_抽样页",
                              candidate_fitz_dirs(args.pymupdf_dir), docx_path)
    capabilities = detect_capabilities(args.browser, args.pymupdf_dir)
    previous.update({"passed": verification["passed"], "errors": verification["errors"],
                     "warnings": base_warnings + verification["warnings"],
                     "capabilities": capabilities, "verificationReport": str(report_path)})
    build_path.write_text(json.dumps(previous, ensure_ascii=False, indent=2), encoding="utf-8")
    previous["buildReport"] = str(build_path)
    return previous


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="个人电子教材 Markdown→DOCX→PDF 离线构建工具（科技风自然留白版）。")
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--book", action="append", help="册名/目录名；可重复，例如 --book 01-计算机网络")
    select.add_argument("--all", action="store_true", help="构建全部三册")
    parser.add_argument("--source-dir", type=Path, help="自定义/测试 Markdown 目录；仍不修改源文件")
    parser.add_argument("--title", help="封面和输出文件名标题；单册时可用")
    parser.add_argument("--version", help="覆盖元数据版本，默认 v1.0")
    parser.add_argument("--source-date", help="资料截止日期 YYYY-MM-DD；覆盖 source_date 元数据")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT, help=f"产物目录，默认 {DEFAULT_OUTPUT}")
    parser.add_argument("--preflight-only", action="store_true", help="只读解析并检查 Mermaid/本机能力，不生成 DOCX/PDF")
    parser.add_argument("--verify-only", action="store_true", help="不重建，只重验上次构建的 DOCX/PDF")
    parser.add_argument("--browser", help="本机 Chrome/Edge exe；仅用于本地 Mermaid SVG 光栅化")
    parser.add_argument("--pymupdf-dir", action="append", default=[], help="已有隔离 PyMuPDF 包目录；可重复，不安装依赖")
    parser.add_argument("--word-timeout", type=int, default=300, help="Word COM 更新域和导出超时秒数，默认 300")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    if args.preflight_only and args.verify_only:
        parser.error("--preflight-only 与 --verify-only 不能同时使用。")
    if args.source_dir and (args.all or (args.book and len(args.book) > 1)):
        parser.error("--source-dir 一次只构建一个自定义目录。")
    if args.word_timeout < 30:
        parser.error("--word-timeout 至少 30 秒。")
    try:
        books = resolve_books(args)
        capabilities = detect_capabilities(args.browser, args.pymupdf_dir)
        results = []
        for book in books:
            if args.preflight_only:
                result = preflight(book, args.output_dir.resolve(), capabilities)
            elif args.verify_only:
                result = verify_only(book, args)
            else:
                result = build_book(book, args, capabilities)
            results.append(result)
        print(json.dumps({"results": results}, ensure_ascii=False, indent=2))
        return 0 if all(result.get("passed") for result in results) else 2
    except (OSError, ValueError, RuntimeError, MermaidError, MarkdownError) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
