from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(r'E:/dsh结算/study')
TOOLS = ROOT / '总结/期末复习/tools'
SUBJECTS = ['计算机网络', '离散数学', '概率论与数理统计', '管理信息系统']


def run(command: list[str]) -> None:
    print('RUN ' + json.dumps(command, ensure_ascii=False), flush=True)
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('subjects', nargs='*', choices=SUBJECTS, help='只构建指定科目；默认四科')
    parser.add_argument('--verify-only', action='store_true', help='不重建，只按当前源稿复验已有 PDF')
    args = parser.parse_args()
    run([sys.executable, str(TOOLS / 'assemble_review.py')])
    for subject in args.subjects or SUBJECTS:
        command = [
            sys.executable,
            str(ROOT / '教材/tools/build_books.py'),
            '--source-dir', str(ROOT / '总结/期末复习/分科构建源稿' / subject),
            '--output-dir', str(ROOT / '总结/期末复习/导出'),
            '--title', subject,
            '--version', 'v1.0',
            '--source-date', '2026-12-10',
            '--word-timeout', '1800',
        ]
        if args.verify_only:
            command.append('--verify-only')
        run(command)
    print('BUILDS_PASSED: ' + '、'.join(args.subjects or SUBJECTS), flush=True)


if __name__ == '__main__':
    main()
