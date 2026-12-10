from __future__ import annotations

from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import sys

ROOT = Path(r'E:/dsh结算/study')
SOURCE = ROOT / '总结/期末复习/源稿'
OUTPUT = ROOT / '_tmp/期末复习/合订审计'
FINAL_MD = OUTPUT / '四科期末复习总结.md'
SEPARATE = ROOT / '总结/期末复习/分科构建源稿'
sys.path.insert(0, str(ROOT / '教材/tools'))
from latex_lite import latex_to_runs  # noqa: E402

PARTS = [
    ('计算机网络.md', '第一编  计算机网络', '第1—6章', '按现有课件重构；章末概念自检不提供答案'),
    ('离散数学.md', '第二编  离散数学', '第1、3、5章', '练习转述或改编自现有课件；缺章不补写'),
    ('概率论与数理统计.md', '第三编  概率论与数理统计', '第1—8章复习范围', '按2017/2019资料整理，范围以任课教师最新通知为准'),
    ('管理信息系统.md', '第四编  管理信息系统', '第1—5章', '旧题库整理，不作为新版教材配套资料或教师范围证明'),
]


def normalize_dollars(text: str) -> str:
    """Normalize math delimiters; never alter LaTeX's internal double-backslash line breaks."""
    for delimiter in ('(', ')', '[', ']'):
        text = text.replace('\\\\' + delimiter, '\\' + delimiter)
    text = re.sub(r'\$\$(.*?)\$\$', lambda m: '\\[\n' + m.group(1).strip() + '\n\\]', text, flags=re.S)
    text = re.sub(r'(?<!\$)\$([^$\n]+)\$(?!\$)', lambda m: '\\(' + m.group(1) + '\\)', text)
    # Prevent inequality signs from being mistaken for raw HTML by the Markdown parser.
    text = re.sub(r'\\\[(.*?)\\\]', lambda m: '\\[' + m.group(1).replace('<', '\\lt ').replace('>', '\\gt ') + '\\]', text, flags=re.S)
    text = re.sub(r'\\\((.*?)\\\)', lambda m: '\\(' + m.group(1).replace('<', '\\lt ').replace('>', '\\gt ') + '\\)', text)
    return text


def add_network_blanks(text: str) -> tuple[str, int]:
    lines = text.splitlines()
    out: list[str] = []
    in_self_test = False
    pending = False
    count = 0
    for line in lines:
        if line.startswith('## ') or line.startswith('**自检问题'):
            if pending:
                out.extend(['', '> 【作答留白：4行】', ''])
                count += 1
                pending = False
            in_self_test = line.startswith('**自检问题')
        is_item = in_self_test and bool(re.match(r'^\d+\.\s+', line))
        if pending and is_item:
            out.extend(['', '> 【作答留白：4行】', ''])
            count += 1
            pending = False
        if is_item:
            pending = True
        out.append(line)
    if pending:
        out.extend(['', '> 【作答留白：4行】', ''])
        count += 1
    return '\n'.join(out), count


def add_probability_blanks(text: str) -> tuple[str, int]:
    lines = text.splitlines()
    out: list[str] = []
    pending = False
    count = 0
    for line in lines:
        is_exercise = bool(re.match(r'^\*\*练习\d+', line))
        is_heading = line.startswith('#')
        if pending and (is_exercise or is_heading):
            out.extend(['', '> 【作答留白：5行】', ''])
            count += 1
            pending = False
        if is_exercise:
            pending = True
        out.append(line)
    if pending:
        out.extend(['', '> 【作答留白：5行】', ''])
        count += 1
    return '\n'.join(out), count


def add_discrete_blanks(text: str) -> tuple[str, int]:
    lines = text.splitlines()
    out: list[str] = []
    in_exercises = False
    pending = False
    answer_lines = 3
    count = 0
    for line in lines:
        if line.startswith('#### '):
            if pending:
                out.extend(['', f'> 【作答留白：{answer_lines}行】', ''])
                count += 1
                pending = False
            in_exercises = '典型小例题' in line and '练习' in line
        is_item = in_exercises and bool(re.match(r'^\d+\.\s+', line))
        if pending and is_item:
            out.extend(['', f'> 【作答留白：{answer_lines}行】', ''])
            count += 1
            pending = False
        if is_item:
            pending = True
            answer_lines = 5 if re.search(r'证明|画出|构造|设计|分析|说明理由|判断并说明', line) else 3
        out.append(line)
    if pending:
        out.extend(['', f'> 【作答留白：{answer_lines}行】', ''])
        count += 1
    return '\n'.join(out), count


def add_management_blanks(text: str) -> tuple[str, int]:
    lines = text.splitlines()
    out: list[str] = []
    in_exercises = False
    pending = False
    answer_lines = 2
    count = 0
    for line in lines:
        if line.startswith('### '):
            if pending:
                out.extend(['', f'> 【作答留白：{answer_lines}行】', ''])
                count += 1
                pending = False
            in_exercises = line.strip() == '### 本章练习'
        is_item = in_exercises and bool(re.match(r'^\d+\.\s+【来源：', line))
        if pending and is_item:
            out.extend(['', f'> 【作答留白：{answer_lines}行】', ''])
            count += 1
            pending = False
        if is_item:
            pending = True
            if '单项选择题' in line:
                answer_lines = 1
            elif '问答题' in line or '应用题' in line:
                answer_lines = 5
            else:
                answer_lines = 2
        out.append(line)
    if pending:
        out.extend(['', f'> 【作答留白：{answer_lines}行】', ''])
        count += 1
    return '\n'.join(out), count


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    SEPARATE.mkdir(parents=True, exist_ok=True)
    introduction = '''---
title: 四科期末复习总结（内容审校稿）
version: v1.0
source_date: 2026-12-10
---
# 资料说明

本资料只依据本次提供并已完成文字提取的课件、复习资料和题库整理，不代替任课教师最新通知。正式交付按科目分为四份PDF；各科均不附答案，资料中的练习保留出处，计算机网络各章另附概念自检题。

| 编 | 覆盖范围 | 资料边界 |
|---|---|---|
| 计算机网络 | 第1—6章 | 现有课件首页写《简明教程》第3版，不能冒充第4版逐页对应 |
| 离散数学 | 第1、3、5章 | 仅整理现有三章，练习均标明转述或改编 |
| 概率论与数理统计 | 第1—8章复习范围 | 主要依据2017/2019复习资料，未验证本学期考试范围 |
| 管理信息系统 | 第1—5章 | 旧版题库整理，不是《数字智能时代的管理信息系统》配套资料 |

'''
    chunks = [introduction]
    audit: dict[str, object] = {'parts': [], 'blank_counts': {}, 'formula_counts': {}, 'separateFiles': []}
    for filename, part_title, scope, boundary in PARTS:
        path = SOURCE / filename
        text = path.read_text(encoding='utf-8')
        text = normalize_dollars(text)
        if filename == '计算机网络.md':
            text, blanks = add_network_blanks(text)
        elif filename == '概率论与数理统计.md':
            text, blanks = add_probability_blanks(text)
        elif filename == '离散数学.md':
            text, blanks = add_discrete_blanks(text)
        elif filename == '管理信息系统.md':
            text, blanks = add_management_blanks(text)
        subject = part_title.split('  ', 1)[1]
        separate_text = re.sub(r'^# .*$', '# ' + subject, text, count=1, flags=re.M)
        separate_path = SEPARATE / subject / (subject + '.md')
        separate_path.parent.mkdir(parents=True, exist_ok=True)
        separate_path.write_text(separate_text.strip() + '\n', encoding='utf-8')
        audit['separateFiles'].append({'subject': subject, 'path': str(separate_path), 'sha256': hashlib.sha256(separate_path.read_bytes()).hexdigest()})
        combined_text = re.sub(r'^# .*$', '# ' + part_title, text, count=1, flags=re.M)
        chunks.append(combined_text.strip() + '\n')
        audit['parts'].append({'source': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'part': part_title, 'scope': scope, 'boundary': boundary})
        audit['blank_counts'][filename] = blanks

    final = '\n'.join(chunks)
    if '$$' in final or re.search(r'(?<!\$)\$[^$\n]+\$(?!\$)', final):
        raise ValueError('仍有未转换的美元符号公式')
    formulas = []
    for match in re.finditer(r'\\\[(.*?)\\\]|\\\((.*?)\\\)', final, flags=re.S):
        formula = match.group(1) if match.group(1) is not None else match.group(2)
        formulas.append((match.start(), formula))
        try:
            latex_to_runs(formula)
        except Exception as exc:
            line = final.count('\n', 0, match.start()) + 1
            raise ValueError(f'{FINAL_MD}:{line} 公式无法转换：{exc}；{formula[:160]}') from exc
    audit['formula_counts'] = dict(Counter(re.findall(r'\\([A-Za-z]+)', '\n'.join(f for _, f in formulas))))
    audit['formulas'] = len(formulas)
    audit['answer_spaces'] = sum(audit['blank_counts'].values())
    audit['raw_answer_headings'] = re.findall(r'^(?:#{1,6}\s*)?(?:参考答案|答案|答案与解析)\s*$', final, flags=re.M)
    if audit['raw_answer_headings']:
        raise ValueError('整合稿出现答案标题，停止构建')
    FINAL_MD.write_text(final, encoding='utf-8')
    (SEPARATE / '整合审计.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'audit_output': str(FINAL_MD), 'separate_files': audit['separateFiles'], 'formulas': len(formulas), 'answer_spaces': audit['answer_spaces'], 'blank_counts': audit['blank_counts'], 'bytes': FINAL_MD.stat().st_size}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
