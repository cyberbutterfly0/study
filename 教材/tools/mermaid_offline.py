"""Offline Mermaid subset renderer: flowchart/graph and sequenceDiagram.

The renderer creates SVG locally and uses an installed Chromium browser only as
an SVG-to-PNG rasterizer. It has no online fallback and never runs diagram HTML.
Unsupported syntax raises MermaidError with a source-relative explanation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from pathlib import Path
import hashlib
import math
import os
import re
import shutil
import subprocess
from typing import Iterable
from urllib.parse import quote


class MermaidError(ValueError):
    pass


@dataclass
class Node:
    ident: str
    label: str
    shape: str = "rect"
    rank: int = 0
    x: float = 0
    y: float = 0
    w: float = 120
    h: float = 50


@dataclass
class Edge:
    source: str
    target: str
    label: str = ""
    dotted: bool = False


@dataclass
class Diagram:
    svg: str
    width: int
    height: int
    kind: str
    warnings: list[str] = field(default_factory=list)


def _units(text: str) -> float:
    return sum(1.0 if ord(c) < 128 else 1.85 for c in text)


def _clean_label(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    return value.replace("&quot;", '"').replace("&amp;", "&")


def _wrap_label(value: str, maximum: float = 21) -> list[str]:
    result: list[str] = []
    for source_line in _clean_label(value).split("\n"):
        line = ""
        width = 0.0
        for char in source_line:
            step = 1.0 if ord(char) < 128 else 1.85
            if line and width + step > maximum:
                result.append(line)
                line, width = char, step
            else:
                line += char
                width += step
        result.append(line or " ")
    return result[:4]


def _node_decl(text: str, pos: int) -> tuple[str, str, str, int] | None:
    match = re.match(r"([A-Za-z][\w-]*)", text[pos:])
    if not match:
        return None
    ident = match.group(1)
    pos += len(ident)
    label, shape = ident, ""
    if pos < len(text) and text[pos] in "[{(":
        opening = text[pos]
        closing = {"[": "]", "{": "}", "(": ")"}[opening]
        end = text.find(closing, pos + 1)
        if end < 0:
            raise MermaidError(f"节点 {ident} 的 {opening} 没有闭合。")
        label = _clean_label(text[pos + 1 : end])
        shape = "diamond" if opening == "{" else "round" if opening == "(" else "rect"
        pos = end + 1
    return ident, label, shape, pos


def _parse_flowchart(source: str) -> tuple[str, dict[str, Node], list[Edge]]:
    lines = source.splitlines()
    if not lines:
        raise MermaidError("Mermaid 图为空。")
    first = re.match(r"^\s*(?:flowchart|graph)\s+(LR|RL|TD|TB)\s*$", lines[0], re.I)
    if not first:
        raise MermaidError("仅支持 flowchart/graph LR、TD 或 TB；首行必须声明方向。")
    direction = first.group(1).upper()
    if direction == "RL":
        raise MermaidError("暂不支持 RL；请改为 LR 并调整声明顺序。")
    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    for line_number, raw in enumerate(lines[1:], 2):
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if re.match(r"^(?:classDef|class|style|linkStyle|subgraph|end|click|accTitle|accDescr)\b", line):
            raise MermaidError(f"第 {line_number} 行使用了本离线子集不支持的语句：{line.split()[0]}")
        left = _node_decl(line, 0)
        if not left:
            raise MermaidError(f"第 {line_number} 行无法解析节点：{line}")
        source_id, source_label, source_shape, pos = left
        if source_id not in nodes:
            nodes[source_id] = Node(source_id, source_label, source_shape or "rect")
        elif source_shape:
            nodes[source_id].label = source_label
            nodes[source_id].shape = source_shape
        rest = line[pos:].strip()
        if not rest:
            continue
        target = None
        label = ""
        dotted = False
        patterns = [
            (r"^-\.\s*(.*?)\s*\.->\s*", True),
            (r"^--\s+([^-]+?)\s+-->\s*", False),
            (r"^-->\s*(?:\|([^|]*)\|)?\s*", False),
            (r"^---\s*(?:\|([^|]*)\|)?\s*", False),
        ]
        for pattern, is_dotted in patterns:
            match = re.match(pattern, rest)
            if match:
                label = _clean_label(match.group(1) or "")
                dotted = is_dotted
                rest = rest[match.end() :]
                target = _node_decl(rest, 0)
                break
        if not target:
            raise MermaidError(f"第 {line_number} 行连线不受支持：{raw.strip()}。支持 -->、-- 标签 -->、-. 标签 .->。")
        target_id, target_label, target_shape, end = target
        if rest[end:].strip():
            raise MermaidError(f"第 {line_number} 行一条语句只能描述一条连线；请拆成多行。")
        if target_id not in nodes:
            nodes[target_id] = Node(target_id, target_label, target_shape or "rect")
        elif target_shape:
            nodes[target_id].label = target_label
            nodes[target_id].shape = target_shape
        edges.append(Edge(source_id, target_id, label, dotted))
    if not nodes:
        raise MermaidError("flowchart 没有节点。")
    # First-reach BFS gives deterministic ranks and preserves back edges in
    # request/response cycles instead of rejecting the whole diagram.
    from collections import deque
    visited: set[str] = set()
    for root in nodes:
        if root in visited:
            continue
        nodes[root].rank = 0
        visited.add(root)
        queue = deque([root])
        while queue:
            key = queue.popleft()
            for edge in edges:
                if edge.source != key or edge.target in visited:
                    continue
                visited.add(edge.target)
                nodes[edge.target].rank = nodes[key].rank + 1
                queue.append(edge.target)
    return direction, nodes, edges


def _flowchart_svg(source: str) -> Diagram:
    direction, nodes, edges = _parse_flowchart(source)
    for node in nodes.values():
        lines = _wrap_label(node.label)
        node.w = min(190, max(104, max(_units(line) for line in lines) * 7.4 + 26))
        node.h = max(50, len(lines) * 21 + 18)
    ranks: dict[int, list[Node]] = {}
    for node in nodes.values():
        ranks.setdefault(node.rank, []).append(node)
    warnings: list[str] = []
    band_height: dict[int, float] = {}
    rank_position: dict[int, tuple[float, float]] = {}
    if direction == "LR":
        # Four columns per visual band keep labels readable at the 123 mm text
        # width. A long LR chain snakes to a new band instead of shrinking text.
        max_rank = max(ranks)
        y_cursor = 28.0
        for band in range(max_rank // 4 + 1):
            band_ranks = [r for r in range(band * 4, min(band * 4 + 4, max_rank + 1))]
            heights = []
            for rank in band_ranks:
                members = ranks[rank]
                height = sum(n.h for n in members) + 20 * (len(members) - 1)
                heights.append(height)
                band_height[rank] = height
            band_max = max(heights)
            x_cursor = 24.0
            for rank in band_ranks:
                members = ranks[rank]
                width = max(n.w for n in members)
                y = y_cursor + (band_max - band_height[rank]) / 2
                for node in members:
                    node.x, node.y = x_cursor, y
                    y += node.h + 20
                rank_position[rank] = (x_cursor, y_cursor)
                x_cursor += width + 74
            y_cursor += band_max + 104
        width = max(300, math.ceil(max(n.x + n.w for n in nodes.values()) + 24))
        height = y_cursor - 76
    else:
        y_cursor = 26.0
        max_width = 0.0
        for rank in sorted(ranks):
            members = ranks[rank]
            x_cursor = 24.0
            for node in members:
                node.x, node.y = x_cursor, y_cursor
                x_cursor += node.w + 34
            max_width = max(max_width, x_cursor)
            y_cursor += max(n.h for n in members) + 88
        width, height = max(max_width - 10, 300), y_cursor - 60
    width, height = math.ceil(width), math.ceil(height)
    if width > 1400 or height > 2200:
        warnings.append(f"图画布为 {width}×{height}，嵌入 A4 后请人工检查字号。")
    parts = [_svg_header(width, height), _arrow_defs()]
    for edge in edges:
        a, b = nodes[edge.source], nodes[edge.target]
        same_band = direction != "LR" or a.rank // 4 == b.rank // 4
        if direction == "LR" and same_band:
            if b.rank < a.rank:
                x1, y1, x2, y2 = a.x, a.y + a.h / 2, b.x + b.w, b.y + b.h / 2
            else:
                x1, y1, x2, y2 = a.x + a.w, a.y + a.h / 2, b.x, b.y + b.h / 2
            path = f"M {x1:.1f} {y1:.1f} C {(x1+x2)/2:.1f} {y1:.1f}, {(x1+x2)/2:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
        elif direction == "LR":
            x1, y1, x2, y2 = a.x + a.w / 2, a.y + a.h, b.x + b.w / 2, b.y
            path = f"M {x1:.1f} {y1:.1f} C {x1:.1f} {(y1+y2)/2:.1f}, {x2:.1f} {(y1+y2)/2:.1f}, {x2:.1f} {y2:.1f}"
        else:
            x1, y1, x2, y2 = a.x + a.w / 2, a.y + a.h, b.x + b.w / 2, b.y
            path = f"M {x1:.1f} {y1:.1f} C {x1:.1f} {(y1+y2)/2:.1f}, {x2:.1f} {(y1+y2)/2:.1f}, {x2:.1f} {y2:.1f}"
        dash = ' stroke-dasharray="6 5"' if edge.dotted else ""
        parts.append(f'<path d="{path}" fill="none" stroke="#637482" stroke-width="1.8"{dash} marker-end="url(#arrow)"/>')
        if edge.label:
            lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 8
            label_width = max(34, _units(edge.label) * 6.4 + 14)
            parts.append(f'<rect x="{lx-label_width/2:.1f}" y="{ly-14:.1f}" width="{label_width:.1f}" height="22" rx="4" fill="#ffffff"/>')
            parts.append(f'<text x="{lx:.1f}" y="{ly+2:.1f}" text-anchor="middle" class="edge-label">{escape(edge.label)}</text>')
    for node in nodes.values():
        lines = _wrap_label(node.label)
        if node.shape == "diamond":
            cx, cy = node.x + node.w / 2, node.y + node.h / 2
            points = f"{cx},{node.y} {node.x+node.w},{cy} {cx},{node.y+node.h} {node.x},{cy}"
            parts.append(f'<polygon points="{points}" fill="#F3F7F7" stroke="#167B78" stroke-width="1.5"/>')
        else:
            radius = 18 if node.shape == "round" else 7
            parts.append(f'<rect x="{node.x}" y="{node.y}" width="{node.w}" height="{node.h}" rx="{radius}" fill="#F3F7F7" stroke="#167B78" stroke-width="1.5"/>')
        start_y = node.y + node.h / 2 - (len(lines) - 1) * 10 + 5
        for index, line in enumerate(lines):
            parts.append(f'<text x="{node.x+node.w/2:.1f}" y="{start_y+index*21:.1f}" text-anchor="middle" class="node-label">{escape(line)}</text>')
    parts.append("</svg>")
    return Diagram("".join(parts), width, height, "flowchart", warnings)


def _state_svg(source: str) -> Diagram:
    """Translate the common stateDiagram-v2 transition subset to flowchart layout."""
    aliases: dict[str, str] = {}
    labels: dict[str, str] = {}
    ids: dict[str, str] = {}
    transitions: list[tuple[str, str, str]] = []

    def ident(raw: str, is_start: bool = False, is_end: bool = False) -> str:
        raw = raw.strip()
        if raw == "[*]":
            key = "START" if is_start else "END"
            labels[key] = "开始" if is_start else "结束"
            return key
        key = aliases.get(raw, raw)
        if not re.fullmatch(r"[\w\-\u0080-\uffff]+", key):
            raise MermaidError(f"stateDiagram-v2 状态名不受支持：{raw}")
        if key not in ids:
            ids[key] = f"S{len(ids)}"
            labels.setdefault(key, key)
        return ids[key]

    for line_number, raw in enumerate(source.splitlines()[1:], 2):
        line = raw.strip()
        if not line or line.startswith("%%") or re.fullmatch(r"direction\s+(?:TB|TD|LR|RL|BT)", line, re.I):
            continue
        declaration = re.match(r'^state\s+"([^"]+)"\s+as\s+([\w-]+)$', line, re.I)
        if declaration:
            aliases[declaration.group(2)] = declaration.group(2)
            labels[declaration.group(2)] = declaration.group(1)
            continue
        if "-->" not in line:
            raise MermaidError(f"stateDiagram-v2 第 {line_number} 行不受支持：{line}。仅支持状态转换、[*]、state 别名和边标签。")
        left, right = line.split("-->", 1)
        target, separator, edge_label = right.strip().partition(":")
        source_id = ident(left, is_start=True)
        target_id = ident(target, is_end=True)
        transitions.append((source_id, target_id, _clean_label(edge_label.strip()) if separator else ""))
    if not transitions:
        raise MermaidError("stateDiagram-v2 至少需要一条状态转换。")
    flow = ["flowchart TD"]
    for source_id, target_id, edge_label in transitions:
        # ids values are ASCII; recover labels through the reverse mapping.
        reverse = {value: key for key, value in ids.items()}
        left_key = reverse.get(source_id, source_id)
        right_key = reverse.get(target_id, target_id)
        left_shape = f"{source_id}({labels.get(left_key, left_key)})" if source_id == "START" else f"{source_id}[{labels.get(left_key, left_key)}]"
        right_shape = f"{target_id}({labels.get(right_key, right_key)})" if target_id == "END" else f"{target_id}[{labels.get(right_key, right_key)}]"
        flow.append(f"{left_shape} -->|{edge_label}| {right_shape}" if edge_label else f"{left_shape} --> {right_shape}")
    diagram = _flowchart_svg("\n".join(flow))
    diagram.kind = "stateDiagram-v2"
    return diagram


def _sequence_svg(source: str) -> Diagram:
    lines = source.splitlines()
    if not lines or not re.match(r"^\s*sequenceDiagram\s*$", lines[0], re.I):
        raise MermaidError("不是 sequenceDiagram。")
    participants: dict[str, str] = {}
    messages: list[tuple[str, str, str, bool, bool, bool]] = []
    for line_number, raw in enumerate(lines[1:], 2):
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        participant = re.match(r"^(?:participant|actor)\s+([A-Za-z][\w-]*)(?:\s+as\s+(.+))?$", line, re.I)
        if participant:
            participants[participant.group(1)] = _clean_label(participant.group(2) or participant.group(1))
            continue
        note = re.match(r"^Note\s+over\s+([A-Za-z][\w-]*)(?:\s*,\s*([A-Za-z][\w-]*))?\s*:\s*(.*)$", line, re.I)
        if note:
            first, second, label = note.groups()
            participants.setdefault(first, first)
            if second:
                participants.setdefault(second, second)
            messages.append((first, second or first, _clean_label(label), False, False, True))
            continue
        message = re.match(r"^([A-Za-z][\w-]*?)\s*(-{1,2})(>>?)\s*([A-Za-z][\w-]*)\s*:\s*(.*)$", line)
        if message:
            source_id, dashes, arrow, target_id, label = message.groups()
            participants.setdefault(source_id, source_id)
            participants.setdefault(target_id, target_id)
            messages.append((source_id, target_id, _clean_label(label), dashes == "--", arrow == ">>", False))
            continue
        raise MermaidError(f"sequenceDiagram 第 {line_number} 行不受支持：{line}。仅支持 participant/actor、Note over 与 A->>B: 文本。")
    if not participants or not messages:
        raise MermaidError("sequenceDiagram 至少需要参与者和一条消息。")
    ids = list(participants)
    count = len(ids)
    box_width = min(180, max(112, 650 / max(count, 1)))
    gap = 34
    width = math.ceil(48 + count * box_width + (count - 1) * gap)
    centers = {key: 24 + index * (box_width + gap) + box_width / 2 for index, key in enumerate(ids)}
    height = 102 + len(messages) * 66 + 32
    parts = [_svg_header(width, height), _arrow_defs()]
    for key, label in participants.items():
        x = centers[key] - box_width / 2
        parts.append(f'<rect x="{x}" y="22" width="{box_width}" height="48" rx="6" fill="#F3F7F7" stroke="#167B78" stroke-width="1.5"/>')
        label_lines = _wrap_label(label, 18)
        for index, value in enumerate(label_lines[:2]):
            parts.append(f'<text x="{centers[key]}" y="{47+index*18}" text-anchor="middle" class="node-label">{escape(value)}</text>')
        parts.append(f'<line x1="{centers[key]}" y1="70" x2="{centers[key]}" y2="{height-22}" stroke="#AAB9BD" stroke-width="1.2" stroke-dasharray="4 5"/>')
    for index, (source_id, target_id, label, dotted, filled, is_note) in enumerate(messages):
        y = 110 + index * 66
        x1, x2 = centers[source_id], centers[target_id]
        if is_note:
            left, right = sorted((x1, x2))
            note_width = max(150, right - left + box_width * 0.65)
            note_center = (left + right) / 2
            parts.append(f'<rect x="{note_center-note_width/2}" y="{y-29}" width="{note_width}" height="48" rx="4" fill="#FFF7DB" stroke="#D6B656" stroke-width="1.2"/>')
            for line_index, value in enumerate(_wrap_label(label, max(20, note_width/8))[:2]):
                parts.append(f'<text x="{note_center}" y="{y-7+line_index*17}" text-anchor="middle" class="message-label">{escape(value)}</text>')
            continue
        dash = ' stroke-dasharray="6 5"' if dotted else ""
        if source_id == target_id:
            path = f"M {x1} {y} c 52 0 52 36 0 36"
            parts.append(f'<path d="{path}" fill="none" stroke="#637482" stroke-width="1.7"{dash} marker-end="url(#arrow)"/>')
            parts.append(f'<text x="{x1+60}" y="{y+21}" class="message-label">{escape(label)}</text>')
        else:
            parts.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="#637482" stroke-width="1.7"{dash} marker-end="url(#arrow)"/>')
            label_lines = _wrap_label(label, max(18, abs(x2-x1)/8))
            for line_index, value in enumerate(label_lines[:2]):
                parts.append(f'<text x="{(x1+x2)/2}" y="{y-10-line_index*17}" text-anchor="middle" class="message-label">{escape(value)}</text>')
    parts.append("</svg>")
    warnings = ["参与者较多，嵌入 A4 后请人工检查字号。"] if count > 4 else []
    return Diagram("".join(parts), width, height, "sequenceDiagram", warnings)


def _svg_header(width: int, height: int) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            '<style>text{font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:#182631}'
            '.node-label{font-size:14px;font-weight:600}.edge-label{font-size:12px;fill:#637482}'
            '.message-label{font-size:13px}</style><rect width="100%" height="100%" fill="#ffffff"/>')


def _arrow_defs() -> str:
    return ('<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">'
            '<path d="M0,0 L0,6 L9,3 z" fill="#637482"/></marker></defs>')


def compile_mermaid(source: str) -> Diagram:
    first = source.lstrip().split("\n", 1)[0].strip().lower() if source.strip() else ""
    if first.startswith(("flowchart", "graph")):
        return _flowchart_svg(source)
    if first == "sequencediagram":
        return _sequence_svg(source)
    if first == "statediagram-v2":
        return _state_svg(source)
    raise MermaidError(f"不支持的 Mermaid 类型“{first or '空'}”；本工具离线支持 flowchart/graph、sequenceDiagram 和 stateDiagram-v2 常用子集。")


def find_browser(explicit: str | Path | None = None) -> Path | None:
    candidates: list[str | Path | None] = [explicit, os.environ.get("CHROME_PATH"), shutil.which("chrome"), shutil.which("msedge")]
    candidates += [
        r"C:/Program Files/Google/Chrome/Application/chrome.exe",
        r"C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
        r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        r"C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def render_mermaid(source: str, output_png: str | Path, work_dir: str | Path,
                   browser: str | Path | None = None, timeout: int = 60) -> dict:
    diagram = compile_mermaid(source)
    output_png, work_dir = Path(output_png), Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_png.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    svg_path = work_dir / f"{digest}.svg"
    html_path = work_dir / f"{digest}.html"
    svg_path.write_text(diagram.svg, encoding="utf-8")
    html_path.write_text("<!doctype html><meta charset='utf-8'><style>html,body{margin:0;padding:0;overflow:hidden;background:white}svg{display:block}</style>" + diagram.svg, encoding="utf-8")
    executable = find_browser(browser)
    if executable is None:
        raise MermaidError("已生成 SVG，但未找到本机 Chrome/Edge，无法转成 DOCX 可嵌入的 PNG；可用 --browser 指定浏览器 exe。")
    profile = work_dir / "chrome-profile"
    profile.mkdir(exist_ok=True)
    command = [
        str(executable), "--headless=new", "--disable-gpu", "--disable-background-networking",
        "--disable-component-update", "--disable-default-apps", "--no-first-run", "--no-default-browser-check",
        "--no-proxy-server", "--hide-scrollbars", "--force-device-scale-factor=2",
        f"--user-data-dir={profile}", f"--window-size={diagram.width},{diagram.height}",
        f"--screenshot={output_png}", html_path.resolve().as_uri(),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise MermaidError(f"浏览器渲染 Mermaid 超时（{timeout} 秒）：{output_png.name}") from exc
    if result.returncode != 0 or not output_png.is_file():
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise MermaidError(f"浏览器渲染 Mermaid 失败：{detail[-1] if detail else '未生成 PNG'}")
    from PIL import Image
    with Image.open(output_png) as image:
        actual_size = image.size
        if actual_size[0] < diagram.width or actual_size[1] < diagram.height:
            raise MermaidError(f"Mermaid PNG 尺寸异常：{actual_size}，画布为 {(diagram.width, diagram.height)}")
    return {"kind": diagram.kind, "width": diagram.width, "height": diagram.height,
            "png": str(output_png), "svg": str(svg_path), "browser": str(executable),
            "pixel_size": list(actual_size), "warnings": diagram.warnings}
