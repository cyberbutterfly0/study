from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "02-智能车" / "第5篇-通信与视觉协同.md"
REPORT = ROOT / "tools" / "_selftest" / "car-chapter5-simulation.json"
text = SOURCE.read_text(encoding="utf-8")
blocks = re.findall(r"```python\s*\n(.*?)```", text, flags=re.S)
code = next(block for block in blocks if "def make_frame" in block and "cases =" in block)
namespace = {}
stdout = StringIO()
with redirect_stdout(stdout):
    exec(compile(code, str(SOURCE), "exec"), namespace)
actual = stdout.getvalue().strip().splitlines()
expected = [
    "normal => accept:seq=42,age=20ms",
    "crc_error => reject:crc",
    "duplicate => reject:duplicate",
    "out_of_order => reject:out_of_order",
    "stale => reject:stale_or_future",
]
assert actual == expected, (actual, expected)
assert namespace["crc16"](b"123456789") == 0x29B1
frame = namespace["make_frame"](42, 123456, 291)
expected_hex = "AA 55 01 01 2A 00 40 E2 01 00 0C 00 23 01 01 B4 F8 FF 60 00 28 00 18 00 59 6D"
assert frame.hex(" ").upper() == expected_hex, frame.hex(" ")
result = {
    "passed": True,
    "source": str(SOURCE),
    "checks": ["five fault-injection outputs", "CRC public vector 0x29B1", "26-byte CVP1 example frame 0x6D59"],
    "stdout": actual,
    "frame_hex": expected_hex,
    "limits": "Only the desktop Python whole-frame example was executed. C and MaixPy examples were not compiled or run; no hardware was connected.",
}
REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print("passed=True")
print("\n".join(actual))
print(f"report={REPORT}")
