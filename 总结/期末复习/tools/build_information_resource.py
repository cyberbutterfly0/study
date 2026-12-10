from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

# 复用本机已经验证过的隔离 PyMuPDF，不安装或修改全局 Python 环境。
PYMUPDF = Path(r'E:/dsh结算/study/教材/样张/页面对照/_renderer/lib')
sys.path.insert(0, str(PYMUPDF))
import fitz
from docx import Document

ROOT = Path(r'E:/dsh结算/study')
BASE = ROOT / '总结/期末复习'
TOOLS = ROOT / '教材/tools'
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(BASE / 'tools'))
from assemble_review import normalize_dollars  # noqa: E402
from latex_lite import latex_to_runs  # noqa: E402

SUBJECT = '信息资源管理'
SOURCE = BASE / '源稿' / f'{SUBJECT}.md'
BUILD_SOURCE = BASE / '分科构建源稿' / SUBJECT / f'{SUBJECT}.md'
ASSEMBLY = BASE / '分科构建源稿' / f'{SUBJECT}.assembly.json'
OUT = BASE / '导出'
SOURCE_NAMES = [
    '（第1周） 信息资源管理.pptx',
    '（第2周） 信息资源管理的技术基础.pptx',
    '第4周 信息采集2.pptx',
    '（第5周）第2章-2 信息组织.pptx',
    '（第8周）实验二 信息采集与检索实践.docx',
    '（第9周）实验三 信息组织：分类法、主题标引、元数据方法实践.docx',
    '（第10周）信息分析 -1-词频分析.pptx',
    '（第11周）信息分析2-共词分析+社会网络分析.pptx',
    '（第12周）第2章-4 信息分析 - 情报分析.ppt',
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def geometry(path: Path) -> dict[str, object]:
    doc = Document(path)

    def mm(length: object) -> float | None:
        return round(length.mm, 2) if length is not None else None

    sections = [{
        'pageWidthMm': round(section.page_width.mm, 2),
        'rightMarginMm': round(section.right_margin.mm, 2),
        'usableWidthMm': round((section.page_width - section.left_margin - section.right_margin) / 36000, 2),
    } for section in doc.sections]
    normal = mm(doc.styles['Normal'].paragraph_format.right_indent)
    headings = {}
    for style in doc.styles:
        if style.name in ('Heading 1', 'Heading 2', 'Heading 3') or re.fullmatch(r'TOC \d+', style.name):
            value = mm(style.paragraph_format.right_indent)
            if value is not None:
                headings[style.name] = value
    effective = None
    if sections and normal is not None:
        effective = round(min(section['rightMarginMm'] for section in sections) + normal - 1, 2)
    return {
        'sections': sections,
        'normalRightIndentMm': normal,
        'headingAndTocRightIndentMm': headings,
        'effectiveNormalRightBlankMmAfterSafety': effective,
    }


def prepare() -> None:
    original = SOURCE.read_text(encoding='utf-8')
    missing = [name for name in SOURCE_NAMES if name not in original]
    if missing:
        raise ValueError('来源附录缺少原始文件名：' + '；'.join(missing))
    if '图像信息待核' in original:
        raise ValueError('仍有“图像信息待核”占位，先核查或明确删除该占位段')
    if re.search(r'^(?:#{1,6}\s*)?(?:参考答案|答案|答案与解析)\s*$', original, flags=re.M):
        raise ValueError('源稿出现答案标题，停止构建')
    blanks = len(re.findall(r'^\s*作答：\s*$', original, flags=re.M))
    if blanks == 0:
        raise ValueError('源稿没有作答留白标记')
    text = normalize_dollars(original)
    if '$$' in text or re.search(r'(?<!\$)\$[^$\n]+\$(?!\$)', text):
        raise ValueError('仍有未转换的美元符号公式')
    formulas = []
    for match in re.finditer(r'\\\[(.*?)\\\]|\\\((.*?)\\\)', text, flags=re.S):
        formula = match.group(1) if match.group(1) is not None else match.group(2)
        line = text.count('\n', 0, match.start()) + 1
        try:
            latex_to_runs(formula)
        except Exception as exc:
            raise ValueError(f'{SOURCE}:{line} 公式无法转换：{exc}；{formula[:160]}') from exc
        formulas.append(formula)
    text = re.sub(r'^# .*$', '# ' + SUBJECT, text, count=1, flags=re.M)
    BUILD_SOURCE.parent.mkdir(parents=True, exist_ok=True)
    BUILD_SOURCE.write_bytes((text.strip() + '\n').encode('utf-8'))
    report = {
        'subject': SUBJECT,
        'originalSource': str(SOURCE),
        'originalSourceSha256': digest(SOURCE),
        'buildSource': str(BUILD_SOURCE),
        'buildSourceSha256': digest(BUILD_SOURCE),
        'sourceFilesListed': SOURCE_NAMES,
        'answerSpaces': blanks,
        'formulas': len(formulas),
        'chapters': len(re.findall(r'^## 第[一二三四五六七八九十]+章', text, flags=re.M)),
    }
    ASSEMBLY.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


def verify() -> dict[str, object]:
    assembly = json.loads(ASSEMBLY.read_text(encoding='utf-8'))
    pdf = OUT / f'{SUBJECT}.pdf'
    docx_path = OUT / f'{SUBJECT}.docx'
    build = json.loads((OUT / f'{SUBJECT}.build.json').read_text(encoding='utf-8'))
    verification = json.loads((OUT / f'{SUBJECT}.verify.json').read_text(encoding='utf-8'))
    expected_sources = build['expected']['source_files']
    render = build['render']
    word = build['word']
    doc = fitz.open(pdf)
    text = '\n'.join(page.get_text() for page in doc)
    markers = text.count('作答：')
    page_count = doc.page_count
    doc.close()
    docx = Document(docx_path)
    docx_markers = sum(paragraph.text.strip() == '作答：' for paragraph in docx.paragraphs)
    answer_headings = re.findall(r'^\s*(?:参考答案|答案与解析|答案)\s*$', text, flags=re.M)
    sections = geometry(docx_path)
    source_hash = digest(BUILD_SOURCE)
    checks = {
        'originalSourceHash': assembly['originalSourceSha256'] == digest(SOURCE),
        'singleSource': len(expected_sources) == 1 and expected_sources[0]['path'] == str(BUILD_SOURCE),
        'sourceHash': expected_sources[0]['sha256'] == source_hash == assembly['buildSourceSha256'],
        'pdfBytes': verification['bytes'] == pdf.stat().st_size,
        'baseVerifier': verification['passed'],
        'pageCount': page_count == word['pages'] == verification['pages'],
        'formulaCount': render['formulas'] == verification['formulas'] == assembly['formulas'],
        'answerSpaces': markers == docx_markers == assembly['answerSpaces'],
        'noAnswers': not answer_headings,
        'tocAndBookmarks': verification['tocEntries'] > 0 and verification['bookmarks'] > 0,
        'rasterNoErrors': not verification['fitzErrors'],
        'noTextOverflow': not verification.get('raster', {}).get('textOverflow'),
        'noRightMarginOverflow': not verification.get('raster', {}).get('rightMarginOverflow'),
        'noTinyShortPage': not verification.get('raster', {}).get('shortPages'),
        'rightIndent53Mm': sections['normalRightIndentMm'] is not None
                           and 53.5 <= sections['normalRightIndentMm'] <= 54.5
                           and all(value is not None and 52.5 <= value <= 53.5
                                   for value in sections['headingAndTocRightIndentMm'].values()),
        'effectiveRightBlankAtLeast53Mm': sections['effectiveNormalRightBlankMmAfterSafety'] is not None
                                          and sections['effectiveNormalRightBlankMmAfterSafety'] >= 52.5,
        'docxReadable': bool(sections['sections']),
        'allNineSourcesListed': all(name in SOURCE.read_text(encoding='utf-8') for name in SOURCE_NAMES),
    }
    report = {
        'subject': SUBJECT,
        'passed': all(checks.values()),
        'pages': page_count,
        'formulas': render['formulas'],
        'answerSpaces': markers,
        'chapters': assembly['chapters'],
        'source': str(SOURCE),
        'sourceSha256': assembly['originalSourceSha256'],
        'buildSource': str(BUILD_SOURCE),
        'buildSourceSha256': source_hash,
        'pdf': str(pdf),
        'pdfSha256': digest(pdf),
        'tocEntries': verification['tocEntries'],
        'bookmarks': verification['bookmarks'],
        'externalLinks': verification['externalLinks'],
        'internalLinks': verification['internalLinks'],
        'sectionGeometry': sections,
        'checks': checks,
        'verifierErrors': verification['errors'],
        'verifierWarnings': verification['warnings'],
    }
    (OUT / f'{SUBJECT}.review.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    if not args.verify_only:
        prepare()
        env = dict(os.environ)
        env['PYTHONIOENCODING'] = 'utf-8'
        subprocess.run([
            sys.executable, str(TOOLS / 'build_books.py'),
            '--source-dir', str(BUILD_SOURCE.parent),
            '--output-dir', str(OUT),
            '--title', SUBJECT,
            '--version', 'v1.0',
            '--source-date', '2026-12-10',
            '--word-timeout', '1800',
            '--pymupdf-dir', str(PYMUPDF),
        ], cwd=ROOT, env=env, check=True)
    report = verify()
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    if not report['passed']:
        raise SystemExit(1)
    print('INFORMATION_RESOURCE_BUILD_PASSED', flush=True)


if __name__ == '__main__':
    main()
