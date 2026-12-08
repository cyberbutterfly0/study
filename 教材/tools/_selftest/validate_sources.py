from pathlib import Path
import json
import re
import sys

TOOLS = Path(__file__).resolve().parents[1]
BOOKS = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from build_books import discover_files, EXPECTED_CHAPTER_COUNTS
from mdlite import parse_markdown, parse_inline
from latex_lite import latex_to_runs, latex_to_text
from mermaid_offline import compile_mermaid

report = {"books": {}, "errors": []}

def walk(tokens, source, book):
    for token in tokens:
        if token.kind == "math":
            try:
                latex_to_runs(token.text)
                report["books"][book]["formulas"] += 1
            except Exception as exc:
                report["errors"].append(f"{source}: inline formula {token.text[:80]!r}: {exc}")
        walk(token.children, source, book)

# Regression: shortcut reference links must become actual links.
link = parse_inline("[参考式链接]", {"参考式链接": "https://www.rfc-editor.org/"})
if not any(item.kind == "link" for item in link):
    report["errors"].append("shortcut reference link regression")

for directory in sorted(BOOKS.glob("0[1-3]-*")):
    if not directory.is_dir():
        continue
    paths = discover_files(directory)
    chapter_count = sum(bool(re.match(r"^第\d+篇", path.name)) for path in paths)
    if chapter_count != EXPECTED_CHAPTER_COUNTS[directory.name]:
        report["errors"].append(f"{directory.name}: expected {EXPECTED_CHAPTER_COUNTS[directory.name]} chapters, got {chapter_count}")
    book = report["books"].setdefault(directory.name, {"files": len(paths), "mermaid": 0, "formulas": 0, "kinds": {}})
    for path in paths:
        document = parse_markdown(path)
        for block in document.blocks:
            if block.kind == "math":
                try:
                    latex_to_runs(block.text)
                    book["formulas"] += 1
                except Exception as exc:
                    report["errors"].append(f"{path.name}:{block.line}: {exc}")
            if block.kind == "code" and block.language == "mermaid":
                try:
                    diagram = compile_mermaid(block.text)
                    book["mermaid"] += 1
                    book["kinds"][diagram.kind] = book["kinds"].get(diagram.kind, 0) + 1
                except Exception as exc:
                    report["errors"].append(f"{path.name}:{block.line}: {exc}")
            tokens = []
            if block.kind in {"paragraph", "heading", "quote"}:
                tokens = parse_inline(block.text, document.references)
            elif block.kind == "list":
                for item in block.children:
                    walk(parse_inline(item.text, document.references), f"{path.name}:{item.line}", directory.name)
            elif block.kind == "table":
                for row in block.rows:
                    for cell in row:
                        walk(parse_inline(cell, document.references), f"{path.name}:{block.line}", directory.name)
            walk(tokens, f"{path.name}:{block.line}", directory.name)

output = TOOLS / "_selftest" / "source-validation.json"
output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
raise SystemExit(bool(report["errors"]))
