from __future__ import annotations

import argparse
from pathlib import Path
import sys

PYMUPDF = Path(r'E:/dsh结算/study/教材/样张/页面对照/_renderer/lib')
sys.path.insert(0, str(PYMUPDF))
import fitz  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('pdf', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('pages', nargs='+', type=int, help='1-based PDF page numbers')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(args.pdf)
    for number in args.pages:
        if not 1 <= number <= doc.page_count:
            raise ValueError(f'页码超出范围：{number}/{doc.page_count}')
        target = args.output / f'page-{number:03d}.png'
        doc[number - 1].get_pixmap(matrix=fitz.Matrix(1.7, 1.7), alpha=False).save(target)
        print(target)
    doc.close()


if __name__ == '__main__':
    main()
