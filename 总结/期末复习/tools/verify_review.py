from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import fitz
from docx import Document

ROOT = Path(r'E:/dsh结算/study')
BASE = ROOT / '总结/期末复习'
SOURCE_ROOT = BASE / '分科构建源稿'
OUT = BASE / '导出'
SUBJECTS = ['计算机网络', '离散数学', '概率论与数理统计', '管理信息系统']
AUDIT = json.loads((SOURCE_ROOT / '整合审计.json').read_text(encoding='utf-8'))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def geometry(path: Path) -> dict[str, object]:
    doc = Document(path)

    def mm(length: object) -> float | None:
        return round(length.mm, 2) if length is not None else None

    sections = [
        {
            'pageWidthMm': round(section.page_width.mm, 2),
            'rightMarginMm': round(section.right_margin.mm, 2),
            'usableWidthMm': round((section.page_width - section.left_margin - section.right_margin) / 36000, 2),
        }
        for section in doc.sections
    ]
    # The page margin is 17 mm. The annotation space comes from paragraph
    # indents: headings use 53 mm; Normal uses 54 mm including 1 mm of safety.
    normal = mm(doc.styles['Normal'].paragraph_format.right_indent)
    # Word COM materializes the TOC styles as TOC 11/21/31 in the saved file;
    # the latent built-in names "toc 1" etc. remain present with no indent.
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


def main() -> None:
    books = []
    for subject in SUBJECTS:
        md = SOURCE_ROOT / subject / f'{subject}.md'
        pdf = OUT / f'{subject}.pdf'
        docx_path = OUT / f'{subject}.docx'
        build = json.loads((OUT / f'{subject}.build.json').read_text(encoding='utf-8'))
        verification = json.loads((OUT / f'{subject}.verify.json').read_text(encoding='utf-8'))
        source_entry = next(item for item in AUDIT['separateFiles'] if item['subject'] == subject)
        expected_blanks = AUDIT['blank_counts'][f'{subject}.md']
        source_hash = digest(md)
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
        checks = {
            'singleSource': len(expected_sources) == 1 and expected_sources[0]['path'] == str(md),
            'sourceHash': expected_sources[0]['sha256'] == source_hash == source_entry['sha256'],
            'pdfBytes': verification['bytes'] == pdf.stat().st_size,
            'baseVerifier': verification['passed'],
            'pageCount': page_count == word['pages'] == verification['pages'],
            'formulaCount': render['formulas'] == verification['formulas'],
            'answerSpaces': markers == docx_markers == expected_blanks,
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
        }
        report = {
            'subject': subject,
            'passed': all(checks.values()),
            'pages': page_count,
            'formulas': render['formulas'],
            'answerSpaces': markers,
            'expectedAnswerSpaces': expected_blanks,
            'source': str(md),
            'sourceSha256': source_hash,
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
        books.append(report)
        (OUT / f'{subject}.review.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    total = {
        'passed': all(book['passed'] for book in books),
        'books': books,
        'totals': {
            'pages': sum(book['pages'] for book in books),
            'formulas': sum(book['formulas'] for book in books),
            'answerSpaces': sum(book['answerSpaces'] for book in books),
        },
        'sourceAudit': AUDIT,
    }
    (OUT / '期末复习-四科验收.json').write_text(json.dumps(total, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({
        'passed': total['passed'],
        'totals': total['totals'],
        'books': [{key: book[key] for key in ('subject', 'passed', 'pages', 'formulas', 'answerSpaces', 'checks')} for book in books],
    }, ensure_ascii=False, indent=2))
    if not total['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
