from pathlib import Path
import sys

ROOT = Path(r"E:\dsh结算\study\教材\样张\科技风自然留白版")
sys.path.insert(0, str(ROOT.parent / "页面对照" / "_renderer" / "lib"))
import pymupdf
from PIL import Image, ImageDraw, ImageFont

pdf = ROOT / "科技风自然留白版.pdf"
doc = pymupdf.open(pdf)
print(f"Pages: {len(doc)}")
assert 1 <= len(doc) <= 3
images = []
for i, page in enumerate(doc):
    assert round(page.rect.width, 1) == 595.3
    assert round(page.rect.height, 1) == 841.9
    text = page.get_text()
    forbidden = [x for x in ("旁注", "随手记", "我的观察", "批注区", "点阵") if x in text]
    assert not forbidden, (i + 1, forbidden)
    words = page.get_text("words")
    content = [w for w in words if w[1] > 45 and w[3] < 800]
    bottom = max((w[3] for w in content), default=0)
    print(f"Page {i + 1}: {page.rect.width:.2f} x {page.rect.height:.2f} pt; content bottom={bottom:.1f} pt")
    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.45, 1.45), alpha=False)
    out = ROOT / f"第{i + 1}页.png"
    pix.save(out)
    images.append(Image.open(out).convert("RGB"))

margin, gap, header = 24, 24, 54
canvas = Image.new("RGB", (sum(i.width for i in images) + gap * (len(images) - 1) + margin * 2,
                           max(i.height for i in images) + header + margin * 2), "#E8EBED")
draw = ImageDraw.Draw(canvas)
font = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 23)
draw.text((margin, 13), "现代科技风 · 自然留白版", font=font, fill="#25343D")
x = margin
for image in images:
    canvas.paste(image, (x, header + margin))
    x += image.width + gap
contact = ROOT / "科技风自然留白版-全页预览.png"
canvas.save(contact)
print(contact)
