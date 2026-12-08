from pathlib import Path
import json
import sys

TOOLS = Path(r"E:/dsh结算/study/教材/tools")
sys.path.insert(0, str(TOOLS))
from mdlite import parse_markdown
from mermaid_offline import render_mermaid

source = Path(r"E:/dsh结算/study/教材/01-计算机网络/第3篇-应用协议与抓包分析.md")
document = parse_markdown(source)
out = TOOLS / "_selftest" / "preflight" / "dns-cycle.png"
for block in document.blocks:
    if block.kind == "code" and block.language == "mermaid" and "Root" in block.text:
        result = render_mermaid(block.text, out, out.parent / "dns-cycle-work")
        print(json.dumps(result, ensure_ascii=True, indent=2))
        break
else:
    raise SystemExit("DNS Mermaid block not found")
