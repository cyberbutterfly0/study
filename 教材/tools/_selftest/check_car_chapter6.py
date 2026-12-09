"""第6篇 CRC-16/UMTS 教学实现的可复算桌面测试；不代替嵌入式编译或整车测试。"""
import hashlib
import json
from pathlib import Path


def crc16_umts(data: bytes) -> int:
    crc = 0
    for value in data:
        crc ^= value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x8005) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def main() -> None:
    cases = [
        ("empty", b"", 0x0000),
        ("catalogue_123456789", b"123456789", 0xFEE8),
        ("single_00", bytes([0x00]), 0x0000),
        ("single_FF", bytes([0xFF]), 0x0202),
        ("bytes_00_to_FF", bytes(range(256)), 0x3B7A),
    ]
    results = []
    for name, payload, expected in cases:
        actual = crc16_umts(payload)
        results.append({
            "name": name,
            "length": len(payload),
            "input_sha256": hashlib.sha256(payload).hexdigest(),
            "expected": f"0x{expected:04X}",
            "actual": f"0x{actual:04X}",
            "passed": actual == expected,
        })
    report = {
        "algorithm": "CRC-16/UMTS",
        "width": 16,
        "poly": "0x8005",
        "init": "0x0000",
        "refin": False,
        "refout": False,
        "xorout": "0x0000",
        "check": "0xFEE8",
        "source": "https://reveng.sourceforge.io/crc-catalogue/16.htm#crc.cat.crc-16-umts",
        "passed": all(item["passed"] for item in results),
        "results": results,
        "boundary": "仅Python桌面等价验证；未做C编译、嵌入式运行或整车测试。空输入与单个00同值，说明CRC不能替代长度与语义检查。",
    }
    assert report["passed"], results
    output = Path(__file__).with_name("car-chapter6-crc.json")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("passed=True")
    for item in results:
        print(f"{item['name']} => {item['actual']}")
    print(f"report={output}")


if __name__ == "__main__":
    main()
