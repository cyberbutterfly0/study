"""Small, deterministic Markdown parser for the textbook build.

It intentionally implements only the constructs documented in tools/README.md.
No network access, raw HTML execution, or third-party Markdown package is used.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any


@dataclass
class Inline:
    kind: str
    text: str = ""
    children: list["Inline"] = field(default_factory=list)
    url: str = ""
    title: str = ""


@dataclass
class Block:
    kind: str
    text: str = ""
    level: int = 0
    language: str = ""
    title: str = ""
    line: int = 0
    children: list["Block"] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    aligns: list[str] = field(default_factory=list)
    ordered: bool = False
    start: int = 1
    anchor: str = ""
    url: str = ""


@dataclass
class Document:
    path: Path
    metadata: dict[str, Any]
    blocks: list[Block]
    references: dict[str, str]
    warnings: list[str]


class MarkdownError(ValueError):
    pass


def _split_metadata(lines: list[str]) -> tuple[dict[str, Any], list[str], int]:
    if not lines or lines[0].strip() != "---":
        return {}, lines, 1
    end = next((i for i in range(1, len(lines)) if lines[i].strip() in {"---", "..."}), None)
    if end is None:
        raise MarkdownError("文件以 --- 开始，但没有结束的 YAML front matter 分隔线。")
    raw = "\n".join(lines[1:end])
    try:
        import yaml  # type: ignore
        value = yaml.safe_load(raw) or {}
        if not isinstance(value, dict):
            raise MarkdownError("YAML front matter 必须是键值映射。")
        metadata = value
    except ImportError:
        metadata = {}
        for line in lines[1:end]:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$", line)
            if not match:
                raise MarkdownError(f"未安装 PyYAML；front matter 仅支持顶层标量，无法解析：{line}")
            metadata[match.group(1)] = match.group(2).strip(" '\"")
    return metadata, lines[end + 1 :], end + 2


def _find_closing(text: str, start: int, opening: str, closing: str) -> int:
    depth = 0
    escaped = False
    for i in range(start, len(text)):
        char = text[i]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return i
    return -1


def _link_destination(raw: str) -> tuple[str, str]:
    raw = raw.strip()
    if not raw:
        return "", ""
    if raw.startswith("<"):
        end = raw.find(">")
        if end >= 0:
            return raw[1:end], raw[end + 1 :].strip().strip(" '\"")
    match = re.match(r"^(\S+?)(?:\s+[\"'(](.*)[\"')])?\s*$", raw)
    if not match:
        return raw, ""
    return match.group(1), match.group(2) or ""


def parse_inline(text: str, references: dict[str, str] | None = None) -> list[Inline]:
    references = references or {}
    out: list[Inline] = []
    plain: list[str] = []

    def flush() -> None:
        if plain:
            out.append(Inline("text", "".join(plain)))
            plain.clear()

    i = 0
    specials = "\\`!*[<_\n~"
    while i < len(text):
        char = text[i]
        math = re.match(r"\\{1,4}\((.+?)\\{1,4}\)", text[i:], re.S)
        if math:
            flush()
            out.append(Inline("math", math.group(1)))
            i += len(math.group(0))
            continue
        if char == "\\" and i + 1 < len(text) and text[i + 1] in r"\\`*{}[]()#+-.!_>|~":
            plain.append(text[i + 1])
            i += 2
            continue
        if char == "`":
            run = len(text[i:]) - len(text[i:].lstrip("`"))
            marker = "`" * run
            end = text.find(marker, i + run)
            if end >= 0:
                flush()
                value = text[i + run : end].replace("\n", " ")
                if value.startswith(" ") and value.endswith(" ") and value.strip():
                    value = value[1:-1]
                out.append(Inline("code", value))
                i = end + run
                continue
        is_image = text.startswith("![", i)
        if char == "[" or is_image:
            open_at = i + 1 if is_image else i
            close = _find_closing(text, open_at, "[", "]")
            if close >= 0:
                label = text[open_at + 1 : close]
                destination = title = ""
                end = close + 1
                resolved = False
                if end < len(text) and text[end] == "(":
                    dest_end = _find_closing(text, end, "(", ")")
                    if dest_end >= 0:
                        destination, title = _link_destination(text[end + 1 : dest_end])
                        end = dest_end + 1
                        resolved = True
                elif not is_image and end < len(text) and text[end] == "[":
                    ref_end = text.find("]", end + 1)
                    if ref_end >= 0:
                        ref = text[end + 1 : ref_end] or label
                        key = re.sub(r"\s+", " ", ref.strip()).casefold()
                        if key in references:
                            destination = references[key]
                            end = ref_end + 1
                            resolved = True
                if not resolved and not is_image:
                    key = re.sub(r"\s+", " ", label.strip()).casefold()
                    if key in references:
                        destination = references[key]
                        end = close + 1
                        resolved = True
                if resolved and destination:
                    flush()
                    if is_image:
                        out.append(Inline("image", label, url=destination, title=title))
                    else:
                        out.append(Inline("link", children=parse_inline(label, references), url=destination, title=title))
                    i = end
                    continue
        if text.startswith("<", i):
            match = re.match(r"<((?:https?://|mailto:)[^ <>]+)>", text[i:])
            if match:
                flush()
                out.append(Inline("link", match.group(1), url=match.group(1)))
                i += len(match.group(0))
                continue
        marker = None
        kind = ""
        for candidate, candidate_kind in (("**", "strong"), ("__", "strong"), ("~~", "strike"), ("*", "em"), ("_", "em")):
            if text.startswith(candidate, i):
                marker, kind = candidate, candidate_kind
                break
        if marker:
            if marker == "_" and i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_"):
                plain.append(marker)
                i += 1
                continue
            end = text.find(marker, i + len(marker))
            if end > i + len(marker):
                if marker == "_" and end + len(marker) < len(text) and text[end + len(marker)].isalnum():
                    plain.append(marker)
                    i += 1
                    continue
                flush()
                out.append(Inline(kind, children=parse_inline(text[i + len(marker) : end], references)))
                i = end + len(marker)
                continue
        if char == "\n":
            hard = False
            while plain and plain[-1] == " ":
                plain.pop()
                hard = True
            flush()
            out.append(Inline("break" if hard else "softbreak"))
            i += 1
            continue
        if char in specials:
            # Collect ordinary text until the next possible construct. This also
            # makes unmatched punctuation ordinary text, as Markdown requires.
            next_positions = [text.find(token, i + 1) for token in ("\\", "`", "![", "[", "<", "*", "_", "~~", "\n")]
            next_positions = [p for p in next_positions if p >= 0]
            end = min(next_positions) if next_positions else len(text)
            plain.append(text[i:end])
            i = end
            continue
        next_positions = [text.find(token, i + 1) for token in ("\\", "`", "![", "[", "<", "*", "_", "~~", "\n")]
        next_positions = [p for p in next_positions if p >= 0]
        end = min(next_positions) if next_positions else len(text)
        plain.append(text[i:end])
        i = end
    flush()
    return out


def _split_pipe_row(line: str) -> list[str]:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|") and not value.endswith("\\|"):
        value = value[:-1]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    code_ticks = 0
    i = 0
    while i < len(value):
        char = value[i]
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            current.append(char)
            escaped = True
        elif char == "`":
            run = len(value[i:]) - len(value[i:].lstrip("`"))
            current.append("`" * run)
            if code_ticks == 0:
                code_ticks = run
            elif code_ticks == run:
                code_ticks = 0
            i += run - 1
        elif char == "|" and code_ticks == 0:
            cells.append("".join(current).strip().replace("\\|", "|"))
            current = []
        else:
            current.append(char)
        i += 1
    cells.append("".join(current).strip().replace("\\|", "|"))
    return cells


def _is_table_delimiter(line: str) -> bool:
    cells = _split_pipe_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)


def _block_start(lines: list[str], i: int) -> bool:
    line = lines[i]
    stripped = line.strip()
    if not stripped:
        return True
    if re.match(r"^\s{0,3}\\{1,4}\[\s*$", line):
        return True
    if re.match(r"^\s{0,3}(#{1,6})\s+", line) or re.match(r"^\s{0,3}(`{3,}|~{3,})", line):
        return True
    if re.match(r"^\s{0,3}>", line) or re.match(r"^\s{0,3}(?:[-+*]|\d+[.)])\s+", line):
        return True
    if re.match(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$", line):
        return True
    if i + 1 < len(lines) and "|" in line and _is_table_delimiter(lines[i + 1]):
        return True
    return False


def parse_markdown(path: str | Path, text: str | None = None) -> Document:
    path = Path(path)
    if text is None:
        text = path.read_text(encoding="utf-8-sig")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    metadata, lines, first_line = _split_metadata(text.split("\n"))
    references: dict[str, str] = {}
    kept: list[str] = []
    kept_lines: list[int] = []
    for offset, line in enumerate(lines):
        match = re.match(r"^\s{0,3}\[([^]]+)\]:\s*(\S+)(?:\s+[\"'(].*[\"')])?\s*$", line)
        if match:
            references[re.sub(r"\s+", " ", match.group(1).strip()).casefold()] = match.group(2).strip("<>")
        else:
            kept.append(line)
            kept_lines.append(first_line + offset)
    lines = kept
    blocks: list[Block] = []
    warnings: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        lineno = kept_lines[i]
        if not line.strip():
            i += 1
            continue
        math_open = re.match(r"^\s{0,3}\\{1,4}\[\s*$", line)
        if math_open:
            body: list[str] = []
            start_line = lineno
            i += 1
            while i < len(lines) and not re.match(r"^\s{0,3}\\{1,4}\]\s*$", lines[i]):
                body.append(lines[i])
                i += 1
            if i >= len(lines):
                raise MarkdownError(f"{path.name}:{start_line} 公式块没有结束标记。")
            blocks.append(Block("math", "\n".join(body), line=start_line))
            i += 1
            continue
        fence = re.match(r"^\s{0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            marker, info = fence.group(1), fence.group(2).strip()
            char = marker[0]
            close_re = re.compile(rf"^\s{{0,3}}{re.escape(char)}{{{len(marker)},}}\s*$")
            body: list[str] = []
            start_line = lineno
            i += 1
            while i < len(lines) and not close_re.match(lines[i]):
                body.append(lines[i])
                i += 1
            if i >= len(lines):
                raise MarkdownError(f"{path.name}:{start_line} fenced code 没有结束标记。")
            language, _, title = info.partition(" ")
            blocks.append(Block("code", "\n".join(body), language=language.lower(), title=title.strip(), line=start_line))
            i += 1
            continue
        heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading:
            blocks.append(Block("heading", heading.group(2).strip(), level=len(heading.group(1)), line=lineno))
            i += 1
            continue
        if re.match(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$", line):
            blocks.append(Block("hr", line=lineno))
            i += 1
            continue
        if re.match(r"^\s{0,3}>", line):
            quote: list[str] = []
            start_line = lineno
            while i < len(lines) and re.match(r"^\s{0,3}>", lines[i]):
                quote.append(re.sub(r"^\s{0,3}> ?", "", lines[i]))
                i += 1
            blocks.append(Block("quote", "\n".join(quote), line=start_line))
            continue
        list_match = re.match(r"^(\s{0,9})([-+*]|\d+[.)])\s+(.*)$", line)
        if list_match:
            start_line = lineno
            items: list[Block] = []
            while i < len(lines):
                match = re.match(r"^(\s{0,9})([-+*]|\d+[.)])\s+(.*)$", lines[i])
                if not match:
                    # A continuation belongs to the previous list item only when indented.
                    if items and lines[i].strip() and re.match(r"^\s{2,}\S", lines[i]):
                        items[-1].text += "\n" + lines[i].strip()
                        i += 1
                        continue
                    break
                indent, marker, value = match.groups()
                ordered = marker[0].isdigit()
                start = int(marker[:-1]) if ordered else 1
                item = Block("list_item", value, level=len(indent.expandtabs(4)) // 2,
                             ordered=ordered, start=start, line=kept_lines[i])
                items.append(item)
                i += 1
            blocks.append(Block("list", line=start_line, children=items))
            continue
        if "|" in line and i + 1 < len(lines) and _is_table_delimiter(lines[i + 1]):
            headers = _split_pipe_row(line)
            delimiters = _split_pipe_row(lines[i + 1])
            if len(headers) != len(delimiters):
                raise MarkdownError(f"{path.name}:{lineno} 表头与对齐行的列数不同。")
            aligns = ["center" if d.startswith(":") and d.endswith(":") else "right" if d.endswith(":") else "left" for d in delimiters]
            rows: list[list[str]] = []
            start_line = lineno
            i += 2
            while i < len(lines) and lines[i].strip() and "|" in lines[i] and not _block_start(lines, i):
                row = _split_pipe_row(lines[i])
                if len(row) != len(headers):
                    raise MarkdownError(f"{path.name}:{kept_lines[i]} 表格有 {len(row)} 列，表头有 {len(headers)} 列。")
                rows.append(row)
                i += 1
            blocks.append(Block("table", line=start_line, rows=[headers] + rows, aligns=aligns))
            continue
        # Ordinary paragraph; stop before the next block-level construct.
        paragraph = [line.strip()]
        start_line = lineno
        i += 1
        while i < len(lines) and lines[i].strip() and not _block_start(lines, i):
            paragraph.append(lines[i].strip())
            i += 1
        value = "\n".join(paragraph)
        image = re.fullmatch(r"!\[([^]]*)\]\((.*)\)", value, re.S)
        if image:
            url, title = _link_destination(image.group(2))
            blocks.append(Block("image", image.group(1), title=title, url=url, line=start_line))
        else:
            without_inline_code = re.sub(r"`[^`\n]*`", "", value)
            if re.search(r"</?[A-Za-z][^>]*>", without_inline_code):
                warnings.append(f"{path.name}:{start_line} 原始 HTML 不执行；仅按纯文本保留标签外内容。")
            blocks.append(Block("paragraph", value, line=start_line))
    return Document(path, metadata, blocks, references, warnings)


def plain_inline(text: str, references: dict[str, str] | None = None) -> str:
    """Plain text used for titles/anchors; Markdown delimiters never leak."""
    tokens = parse_inline(text, references)
    parts: list[str] = []
    def visit(items: list[Inline]) -> None:
        for item in items:
            if item.kind in {"text", "code", "math"}:
                parts.append(item.text)
            elif item.kind == "link":
                if item.children:
                    visit(item.children)
                else:
                    parts.append(item.text)
            elif item.kind in {"softbreak", "break"}:
                parts.append(" ")
            elif item.kind != "image":
                visit(item.children)
    visit(tokens)
    return "".join(parts).strip()


def slugify(text: str) -> str:
    value = plain_inline(text).lower().strip()
    value = re.sub(r"[\s]+", "-", value)
    value = "".join(ch for ch in value if ch.isalnum() or ch in "-_" or ord(ch) > 127)
    return value.strip("-") or "section"
