from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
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

SUBJECT = '计算机网络-图文总复习'
SOURCE = BASE / '源稿' / f'{SUBJECT}.md'
BUILD_SOURCE = BASE / '分科构建源稿' / SUBJECT / f'{SUBJECT}.md'
ASSEMBLY = BASE / '分科构建源稿' / f'{SUBJECT}.assembly.json'
OUT = BASE / '导出'
SOURCE_NAMES = [
    '计算机网络总复习2026-2027-1.pptx',
    '第1章 概述.pptx',
    '第2章 物理层.pptx',
    '第3章 数据链路层.pptx',
    '第4章 网络层.pptx',
    '第5章 运输层.pptx',
    '第6章 应用层.pptx',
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
    if re.search(r'图像信息待核|待补图|图片待补|TODO', original):
        raise ValueError('仍有图像或写作占位，停止构建')
    if 'FIGURE:' in original:
        raise ValueError('仍有未替换的FIGURE图位，停止构建')
    if re.search(r'^(?:#{1,6}\s*)?(?:参考答案|答案|答案与解析)\s*$', original, flags=re.M):
        raise ValueError('源稿出现答案标题，停止构建')
    blanks = len(re.findall(r'^\s*作答：\s*$', original, flags=re.M))
    if blanks == 0:
        raise ValueError('源稿没有作答留白标记')
    image_matches = list(re.finditer(r'!\[([^\]]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)', original))
    if len(image_matches) < 18:
        raise ValueError(f'图文版至少需要18幅原课件图，当前只有{len(image_matches)}幅')
    image_records = []
    for match in image_matches:
        caption, url = match.group(1).strip(), match.group(2).strip()
        image_path = (SOURCE.parent / url).resolve()
        if not image_path.is_file():
            raise FileNotFoundError(f'图片不存在：{image_path}')
        if not caption or not re.search(r'第\d+页', caption):
            raise ValueError(f'图片题注必须注明原课件页码：{caption!r}')
        relative = Path(url)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError(f'图片必须使用源稿目录内的可移植相对路径：{url}')
        target = (BUILD_SOURCE.parent / relative).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(image_path, target)
        image_records.append({'caption': caption, 'url': url, 'sha256': digest(image_path)})
    example_matches = list(re.finditer(r'^#{3,4}\s+例题\s+\d+(?:-\d+)?', original, flags=re.M))
    examples = len(example_matches)
    if examples < 8:
        raise ValueError(f'图文版至少需要8道完整例题，当前只有{examples}道')
    for match in example_matches:
        next_heading = re.search(r'^#{1,4}\s+', original[match.end():], flags=re.M)
        end = match.end() + next_heading.start() if next_heading else len(original)
        block = original[match.start():end]
        if '**题目：**' not in block or '**解答：**' not in block or '原课件第' not in block:
            raise ValueError(f'例题必须同时具备原课件来源、题目和解答：{match.group(0)}')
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
        'images': len(image_records),
        'imageFiles': image_records,
        'examples': examples,
        'formulas': len(formulas),
        'chapters': len(re.findall(r'^## 第[一二三四五六七八九十\d]+章', text, flags=re.M)),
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
    pdf_images = sum(len(page.get_images(full=True)) for page in doc)
    markers = len(re.findall(r'^\s*作答：\s*$', text, flags=re.M))
    page_count = doc.page_count
    doc.close()
    docx = Document(docx_path)
    docx_markers = sum(paragraph.text.strip() == '作答：' for paragraph in docx.paragraphs)
    docx_text = '\n'.join(paragraph.text for paragraph in docx.paragraphs)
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
        'imageCount': render.get('images', 0) == assembly['images'] == len(docx.inline_shapes),
        'imageCaptions': all(item['caption'] in docx_text for item in assembly['imageFiles']),
        'pdfImagesEmbedded': pdf_images >= assembly['images'],
        'imageFilesStable': all(
            digest((BUILD_SOURCE.parent / item['url']).resolve()) == item['sha256']
            for item in assembly['imageFiles']
        ),
        'workedExamples': text.count('例题') >= assembly['examples'],
        'sixChaptersComplete': assembly['chapters'] == 6,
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
        'allSevenSourcesListed': all(name in SOURCE.read_text(encoding='utf-8') for name in SOURCE_NAMES),
    }
    report = {
        'subject': SUBJECT,
        'passed': all(checks.values()),
        'pages': page_count,
        'formulas': render['formulas'],
        'answerSpaces': markers,
        'images': assembly['images'],
        'pdfImages': pdf_images,
        'examples': assembly['examples'],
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
            '--version', 'v2.0',
            '--source-date', '2026-12-29',
            '--word-timeout', '1800',
            '--pymupdf-dir', str(PYMUPDF),
        ], cwd=ROOT, env=env, check=True)
    report = verify()
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    if not report['passed']:
        raise SystemExit(1)
    print('NETWORK_VISUAL_BUILD_PASSED', flush=True)


if __name__ == '__main__':
    main()
