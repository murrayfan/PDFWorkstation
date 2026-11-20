"""第 1 階段新增工具：移除 / 擷取頁面、分割群組、PDF 轉 Excel / PPT、裁切、塗黑、修復、圖片紙張。"""
import os

import openpyxl
import pymupdf
import pytest

from pdf_master.pdf_tools import PDFMasterTools as T, PdfLockedError


def texts(path):
    return [p.get_text().strip() for p in pymupdf.open(path)]


# ---------------------------------------------------------------- 頁面整理
def test_remove_pages(tmp_path, pdf5):
    out = T.remove_pages(pdf5, str(tmp_path / "r.pdf"), "2, 4-5")
    assert [t.split()[1] for t in texts(out)] == ["1", "3"]


def test_remove_all_pages_rejected(tmp_path, pdf5):
    with pytest.raises(ValueError, match="至少要保留"):
        T.remove_pages(pdf5, str(tmp_path / "r.pdf"), "1-5")


def test_extract_pages_keeps_order(tmp_path, pdf5):
    out = T.extract_pages(pdf5, str(tmp_path / "e.pdf"), "4, 2")
    assert [t.split()[1] for t in texts(out)] == ["2", "4"]


def test_split_into_groups(tmp_path, pdf5):
    outs = T.split_into_groups(pdf5, str(tmp_path / "parts"), [[1, 2, 3], [4], [5]])
    assert [os.path.basename(p) for p in outs] == ["src_p1-3.pdf", "src_p4.pdf", "src_p5.pdf"]
    assert [len(pymupdf.open(p)) for p in outs] == [3, 1, 1]


def test_locked_pdf_friendly_error(tmp_path, pdf5):
    enc = T.protect_pdf(pdf5, str(tmp_path / "enc.pdf"), "pw")
    for func in (lambda: T.rotate_pdf(enc, str(tmp_path / "x.pdf")),
                 lambda: T.split_into_groups(enc, str(tmp_path / "d"), [[1]]),
                 lambda: T.pdf_to_word(enc, str(tmp_path / "x.docx"))):
        with pytest.raises(PdfLockedError, match="解除密碼"):
            func()


# ---------------------------------------------------------------- 轉檔
def test_pdf_to_excel_detects_table(tmp_path, table_pdf):
    out = T.pdf_to_excel(table_pdf, str(tmp_path / "t.xlsx"))
    wb = openpyxl.load_workbook(out)
    ws = wb[wb.sheetnames[0]]
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    assert rows[0] == ["品名", "數量", "金額"]
    assert rows[1] == ["蘋果", 3, 1200]          # 數字與千分位轉為數值
    assert ws["A1"].font.bold


def test_pdf_to_excel_fallback_text(tmp_path, pdf5):
    out = T.pdf_to_excel(pdf5, str(tmp_path / "t.xlsx"))
    wb = openpyxl.load_workbook(out)
    assert len(wb.sheetnames) == 5 and wb["第1頁"]["A1"].value == "Page 1 hello"


def test_pdf_to_pptx(tmp_path, pdf5):
    from pptx import Presentation
    out = T.pdf_to_pptx(pdf5, str(tmp_path / "s.pptx"), dpi=50)
    prs = Presentation(out)
    assert len(prs.slides) == 5
    assert abs(prs.slide_width / prs.slide_height - 595 / 842) < 0.01


def test_images_to_pdf_a4_fits_and_orients(tmp_path, png, big_jpg):
    out = T.images_to_pdf([big_jpg, png], str(tmp_path / "a4.pdf"), page_size="A4", margin=20)
    doc = pymupdf.open(out)
    assert (round(doc[0].rect.width), round(doc[0].rect.height)) == (595, 842)  # 直式照片 → 直向
    assert (round(doc[1].rect.width), round(doc[1].rect.height)) == (842, 595)  # 橫式圖片 → 橫向
    img_rect = doc[0].get_image_info()[0]["bbox"]
    assert pymupdf.Rect(img_rect) in doc[0].rect + (19, 19, -19, -19)


def _exif_jpeg(path, orientation):
    """200x100 (左半黑、右半白) 的 JPEG，加上 EXIF Orientation 標記"""
    import struct
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
    pix.clear_with(255)
    pix.set_rect(pymupdf.IRect(0, 0, 100, 100), (0, 0, 0))
    jpg = pix.tobytes("jpg")
    ifd = struct.pack(">H", 1) + struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + bytes(4)
    tiff = b"MM" + struct.pack(">HI", 42, 8) + ifd
    app1 = bytes([0xFF, 0xE1]) + struct.pack(">H", len(tiff) + 8) + b"Exif" + bytes(2) + tiff
    path.write_bytes(jpg[:2] + app1 + jpg[2:])
    return str(path)


@pytest.mark.parametrize("orientation, dark_side", [(1, "left"), (6, "top"), (8, "bottom"), (3, "right")])
def test_images_to_pdf_applies_exif_orientation(tmp_path, orientation, dark_side):
    img = _exif_jpeg(tmp_path / "photo.jpg", orientation)
    out = T.images_to_pdf([img], str(tmp_path / "o.pdf"), page_size="original")
    page = pymupdf.open(out)[0]
    pix = page.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
    w, h, s = pix.width, pix.height, pix.samples

    def mean(x0, y0, x1, y1):
        vals = [s[y * w + x] for y in range(y0, y1) for x in range(x0, x1)]
        return sum(vals) / len(vals)

    sides = {"left": mean(0, 0, w // 2, h), "right": mean(w // 2, 0, w, h),
             "top": mean(0, 0, w, h // 2), "bottom": mean(0, h // 2, w, h)}
    assert min(sides, key=sides.get) == dark_side


# ---------------------------------------------------------------- 編輯 / 安全
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_crop_auto_keeps_content(tmp_path, make_pdf, rotation):
    src = make_pdf(tmp_path / "s.pdf", pages=1, rotate=rotation)
    out = T.crop_pdf(src, str(tmp_path / "c.pdf"), mode="auto", margin_mm=5)
    page = pymupdf.open(out)[0]
    assert "Page 1 hello" in page.get_text()
    assert page.cropbox.width < 300 and page.cropbox.height < 100   # 只剩文字附近


def test_crop_margin(tmp_path, pdf5):
    out = T.crop_pdf(pdf5, str(tmp_path / "c.pdf"), mode="margin", margin_mm=10)
    cut = 10 * 72 / 25.4
    assert abs(pymupdf.open(out)[0].cropbox.width - (595 - 2 * cut)) < 0.5


def test_redact_removes_text_permanently(tmp_path, pdf5):
    out = T.redact_pdf(pdf5, str(tmp_path / "r.pdf"), "hello，Page 3")
    allt = "".join(texts(out))
    assert "hello" not in allt and "Page 3" not in allt and "Page 1" in allt


def test_redact_requires_keywords(tmp_path, pdf5):
    with pytest.raises(ValueError):
        T.redact_pdf(pdf5, str(tmp_path / "r.pdf"), " , ")


def test_repair_truncated_pdf(tmp_path, pdf5):
    data = open(pdf5, "rb").read()
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(data[: int(len(data) * 0.9)])       # 截斷尾端 (xref 遺失)
    out = T.repair_pdf(str(broken), str(tmp_path / "fixed.pdf"))
    assert len(pymupdf.open(out)) >= 1
