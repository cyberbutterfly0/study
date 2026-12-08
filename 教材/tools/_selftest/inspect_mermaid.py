from pathlib import Path
import re

root = Path(r"E:/dsh结算/study/教材")
for path in sorted(root.glob("0*/第*.md")):
    text = path.read_text(encoding="utf-8")
    print(f"\n### {path}")
    for match in re.finditer(r"^~~~mermaid[^\n]*\n(.*?)^~~~\s*$|^`{3}mermaid[^\n]*\n(.*?)^`{3}\s*$", text, re.M | re.S):
        body = match.group(1) if match.group(1) is not None else match.group(2)
        print(f"--- line {text[:match.start()].count(chr(10)) + 1} ---\n{body}")
