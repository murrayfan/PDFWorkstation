"""
以「實際渲染」驗證 /Rotate 頁面上的浮水印與頁碼。
注意：get_text() 回傳的是未旋轉座標，不能用來判斷畫面位置，因此這裡直接分析渲染出的像素。
"""
import pymupdf
import pytest

from pdf_master.pdf_tools import PDFMasterTools as T

DPI = 36
SCALE = 72 / DPI


def ink(page, threshold):
    """回傳 (墨跡外框 (畫面座標 pt), 是否左低右高)"""
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    w, s = pix.width, pix.samples
    pts = [(x, y) for y in range(pix.height) for x in range(w) if s[y * w + x] < threshold]
    assert pts, "頁面上沒有任何墨跡"
    xs, ys = zip(*pts)
    bbox = pymupdf.Rect(min(xs), min(ys), max(xs), max(ys)) * SCALE
    mid = (min(xs) + max(xs)) / 2
    left = [y for x, y in pts if x < mid]
    right = [y for x, y in pts if x >= mid]
    rising = bool(left and right) and sum(left) / len(left) > sum(right) / len(right)
    return bbox, rising


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_watermark_centered_and_rising(tmp_path, rotation, make_pdf):
    src = make_pdf(tmp_path / "blank.pdf", pages=1, rotate=rotation)
    # 空白頁：移除示範文字，只留浮水印
    doc = pymupdf.open(src)
    doc[0].add_redact_annot(doc[0].rect)
    doc[0].apply_redactions()
    doc.save(str(tmp_path / "empty.pdf"))
    out = T.add_watermark(str(tmp_path / "empty.pdf"), str(tmp_path / "wm.pdf"), "機密文件 CONFIDENTIAL")
    page = pymupdf.open(out)[0]
    bbox, rising = ink(page, threshold=235)
    center = (bbox.tl + bbox.br) / 2
    assert abs(center.x - page.rect.width / 2) < 25
    assert abs(center.y - page.rect.height / 2) < 25
    assert rising, "浮水印應由左下往右上傾斜"
    assert page.rect.contains(bbox)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_page_number_bottom_center_horizontal(tmp_path, rotation, make_pdf):
    src = make_pdf(tmp_path / "blank.pdf", pages=1, rotate=rotation)
    doc = pymupdf.open(src)
    doc[0].add_redact_annot(doc[0].rect)
    doc[0].apply_redactions()
    doc.save(str(tmp_path / "empty.pdf"))
    out = T.add_page_numbers(str(tmp_path / "empty.pdf"), str(tmp_path / "n.pdf"), style="simple")
    page = pymupdf.open(out)[0]
    bbox, _ = ink(page, threshold=200)
    assert abs((bbox.x0 + bbox.x1) / 2 - page.rect.width / 2) < 10, "應水平置中"
    assert bbox.y1 > page.rect.height - 30, "應位於頁面底部"
    assert bbox.width > bbox.height, "文字應為水平方向"
