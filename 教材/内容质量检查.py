from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
EXPECTED = {
    "01-计算机网络": [
        "第1篇-网络模型与数据链路.md",
        "第2篇-IP路由与传输层.md",
        "第3篇-应用协议与抓包分析.md",
        "第4篇-无线移动与网络安全.md",
    ],
    "02-智能车": [
        "第1篇-系统架构与感知.md",
        "第2篇-嵌入式采样与执行机构.md",
        "第3篇-PID控制与系统联调.md",
        "第4篇-显示与人机交互.md",
        "第5篇-通信与视觉协同.md",
        "第6篇-整车集成与验证.md",
    ],
    "03-项目漏洞": [
        "第1篇-依赖解析与风险定位.md",
        "第2篇-漏洞原理修复与回归.md",
        "第3篇-持续审计与安全基线.md",
    ],
}
REQUIRED_TERMS = {
    "01-计算机网络": ["TCP", "UDP", "IPv4", "ARP", "VLAN", "OSPF", "BGP", "SDN", "DNS", "DHCP", "SMTP", "HTTP", "TLS", "Wireshark", "Wi-Fi", "IPsec"],
    "02-智能车": ["STM32", "MSPM0", "GPIO", "PWM", "ADC", "DMA", "UART", "PID", "编码器", "IMU", "积分饱和", "采样周期", "OLED", "TFT", "消抖", "状态机", "K210", "ROI", "CRC", "透传", "接口契约", "故障注入", "回归矩阵"],
    "03-项目漏洞": ["CVE-2026-59409", "CVE-2026-59410", "CVE-2026-59414", "CVE-2026-104721", "CVE-2021-26291", "Maven", "SBOM", "Nacos", "Logback"],
}
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)\b(?:password|passwd|secret|access[-_]?key)\b\s*[:=]\s*['\"]?[^\s`'\"]{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{20,}={0,2}"),
]
PLACEHOLDER = re.compile(r"(?i)\b(?:TODO|TBD|FIXME|XXX)\b|待补充|待完善|此处略|敬请期待")


def line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def strip_fences(text: str) -> str:
    return re.sub(r"^(```|~~~).*?^\1\s*$", "", text, flags=re.M | re.S)


def check_file(path: Path, book: str) -> tuple[list[dict], list[dict], dict]:
    errors: list[dict] = []
    warnings: list[dict] = []
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    rel = path.relative_to(ROOT).as_posix()

    def add(target: list[dict], code: str, line: int, detail: str):
        target.append({"file": rel, "line": line, "code": code, "detail": detail})

    han_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    if not 8000 <= han_chars <= 12000:
        add(errors, "HAN_LENGTH_OUT_OF_RANGE", 1, f"正文含 {han_chars} 个汉字；用户确认范围为每篇 8000–12000，不能用代码、标点或 Markdown 字符凑数")
    if len(text) < 9000:
        add(errors, "CONTENT_TOO_SHORT", 1, f"仅 {len(text)} 字符，需确认是否仍为未完成稿")
    plain_lines = strip_fences(text).splitlines()
    if not lines or not lines[0].startswith("# "):
        add(errors, "MISSING_H1", 1, "文件必须以唯一一级标题开头")
    if sum(line.startswith("# ") for line in plain_lines) != 1:
        add(errors, "H1_COUNT", 1, "一级标题数量不是 1；代码围栏内的 # 注释不参与统计")

    fence_stack: list[tuple[str, int]] = []
    mermaid_count = 0
    code_count = 0
    for idx, line in enumerate(lines, 1):
        match = re.match(r"^(```|~~~)(.*)$", line)
        if not match:
            continue
        marker, info = match.groups()
        if fence_stack and marker == fence_stack[-1][0]:
            fence_stack.pop()
            continue
        if fence_stack:
            continue
        fence_stack.append((marker, idx))
        if info.strip().lower() == "mermaid":
            mermaid_count += 1
        else:
            code_count += 1
    if fence_stack:
        add(errors, "UNCLOSED_FENCE", fence_stack[-1][1], "代码块未闭合")
    if mermaid_count < 2:
        add(warnings, "FEW_DIAGRAMS", 1, f"Mermaid 图仅 {mermaid_count} 个，检查是否满足本篇图示需求")

    previous_level = 1
    in_fence = False
    fence_marker = ""
    headings = []
    for idx, line in enumerate(lines, 1):
        fm = re.match(r"^(```|~~~)", line)
        if fm:
            if in_fence and fm.group(1) == fence_marker:
                in_fence = False
            elif not in_fence:
                in_fence = True
                fence_marker = fm.group(1)
            continue
        if in_fence:
            continue
        hm = re.match(r"^(#{1,6})\s+(.+)$", line)
        if hm:
            level = len(hm.group(1))
            headings.append((idx, level, hm.group(2)))
            if level > previous_level + 1:
                add(errors, "HEADING_JUMP", idx, f"标题从 H{previous_level} 跳到 H{level}")
            previous_level = level
    normalized = defaultdict(list)
    for idx, level, title in headings:
        normalized[(level, re.sub(r"\s+", "", title))].append(idx)
    for (_, title), locs in normalized.items():
        if len(locs) > 1:
            add(warnings, "DUPLICATE_HEADING", locs[1], f"同级重复标题“{title}”，行号 {locs}")

    for idx, line in enumerate(lines, 1):
        for pattern in SECRET_PATTERNS:
            if pattern.search(line):
                add(errors, "POSSIBLE_SECRET", idx, "疑似密钥或凭据；仅报告位置，不输出匹配内容")
                break
        if PLACEHOLDER.search(line):
            add(warnings, "PLACEHOLDER", idx, "存在占位或待办措辞，交付前确认是否有意保留")

    plain = strip_fences(text)
    for match in re.finditer(r"!?\[([^\]]*)\]\(([^)]+)\)", text):
        label, target = match.groups()
        if target.startswith(("http://", "https://")):
            parsed = urlparse(target)
            if not parsed.netloc:
                add(errors, "BAD_URL", line_no(text, match.start()), target)
        elif target.startswith(("mailto:", "#")):
            continue
        else:
            clean = target.split("#", 1)[0]
            if clean and not (path.parent / clean).resolve().exists():
                add(errors, "MISSING_LINK", line_no(text, match.start()), f"相对链接不存在：{target}")

    exercise_questions = len(re.findall(r"^###\s+题\s*\d+", plain, flags=re.M))
    question_marks = len(re.findall(r"^#{3,5}\s+(?:题\s*\d+|问题\s*\d+|练习\s*\d+|自测\s*\d+)", plain, flags=re.M))
    question_marks += len(re.findall(r"^\d+[.)、]\s*.*[？?]\s*$", plain, flags=re.M))
    if question_marks < 6:
        add(warnings, "QUESTION_COUNT", 1, f"自动识别到 {question_marks} 题，需人工复核是否达到至少 6 题")

    urls = re.findall(r"https?://[^\s)>\]\"']+", text)
    stats = {
        "file": rel,
        "chars": len(text),
        "han_chars": han_chars,
        "lines": len(lines),
        "headings": len(headings),
        "mermaid": mermaid_count,
        "other_code_blocks": code_count,
        "urls": len(urls),
        "exercise_questions": exercise_questions,
        "questions_detected": question_marks,
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    return errors, warnings, stats


def main() -> int:
    all_errors: list[dict] = []
    all_warnings: list[dict] = []
    stats = []
    paragraphs: dict[str, list[str]] = defaultdict(list)

    for book, names in EXPECTED.items():
        book_text_parts = []
        record = ROOT / book / "编写与验证记录.md"
        if not record.exists():
            all_errors.append({"file": record.relative_to(ROOT).as_posix(), "line": 1, "code": "MISSING_RECORD", "detail": "缺少编写与验证记录"})
        for name in names:
            path = ROOT / book / name
            if not path.exists():
                all_errors.append({"file": path.relative_to(ROOT).as_posix(), "line": 1, "code": "MISSING_FILE", "detail": "缺少计划内源稿"})
                continue
            errors, warnings, file_stats = check_file(path, book)
            all_errors.extend(errors)
            all_warnings.extend(warnings)
            stats.append(file_stats)
            text = path.read_text(encoding="utf-8")
            book_text_parts.append(strip_fences(text))
            for para in re.split(r"\n\s*\n", strip_fences(text)):
                norm = re.sub(r"\s+", "", para)
                if len(norm) >= 180 and not para.lstrip().startswith(("#", "|", ">")):
                    paragraphs[hashlib.sha256(norm.encode()).hexdigest()].append(path.relative_to(ROOT).as_posix())
        book_text = "\n".join(book_text_parts)
        for term in REQUIRED_TERMS[book]:
            if term.lower() not in book_text.lower():
                all_errors.append({"file": f"{book}/", "line": 1, "code": "MISSING_COVERAGE", "detail": f"整册未覆盖必需主题：{term}"})
    for locs in paragraphs.values():
        if len(set(locs)) > 1:
            all_warnings.append({"file": "; ".join(sorted(set(locs))), "line": 1, "code": "DUPLICATE_PARAGRAPH", "detail": "跨文件存在 180 字符以上的完全重复段落"})

    totals = {
        "han_chars": sum(item["han_chars"] for item in stats),
        "mermaid_diagrams": sum(item["mermaid"] for item in stats),
        "exercise_questions": sum(item["exercise_questions"] for item in stats),
    }
    report = {
        "root": str(ROOT),
        "expected_source_files": sum(map(len, EXPECTED.values())),
        "source_files_found": len(stats),
        "errors": all_errors,
        "warnings": all_warnings,
        "totals": totals,
        "stats": stats,
    }
    output = ROOT / "内容质量检查报告.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"source_files={len(stats)}/{sum(map(len, EXPECTED.values()))} errors={len(all_errors)} warnings={len(all_warnings)}")
    print(f"han_chars={totals['han_chars']} mermaid_diagrams={totals['mermaid_diagrams']} exercise_questions={totals['exercise_questions']}")
    for item in all_errors + all_warnings:
        print(f"{item['code']}: {item['file']}:{item['line']} {item['detail']}")
    print(f"report={output}")
    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
