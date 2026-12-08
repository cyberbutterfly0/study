from pathlib import Path
from pypdf import PdfReader, PdfWriter

path = Path(r"E:\dsh结算\study\教材\样张\科技风自然留白版\科技风自然留白版.pdf")
reader = PdfReader(path)
assert len(reader.pages) == 2
assert reader.page_layout in (None, "/NoLayout", "/SinglePage")
texts = [page.extract_text() or "" for page in reader.pages]
sizes = [(float(p.mediabox.width), float(p.mediabox.height)) for p in reader.pages]

writer = PdfWriter()
writer.clone_document_from_reader(reader)
writer.page_layout = "/OneColumn"
with path.open("wb") as f:
    writer.write(f)

check = PdfReader(path)
assert check.page_layout == "/OneColumn", check.page_layout
assert len(check.pages) == 2
assert [page.extract_text() or "" for page in check.pages] == texts
assert [(float(p.mediabox.width), float(p.mediabox.height)) for p in check.pages] == sizes
print(f"Verified: {len(check.pages)} pages; page_layout={check.page_layout}; page content and A4 sizes unchanged.")
