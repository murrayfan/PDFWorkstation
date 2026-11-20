"""簽署 PDF：旋轉頁的位置與方向 (以算圖驗證)、文字、簽名圖片處理、簽名頁面 UI。"""
import io
import os

import pymupdf
import pytest
from PIL import Image

from pdf_master import sign as S
from pdf_master.pdf_tools import PDFMasterTools as T


def half_black_png():
    """200x100：左半黑、右半白"""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
    pix.clear_with(255)
    pix.set_rect(pymupdf.IRect(0, 0, 100, 100), (0, 0, 0))
    return pix.tobytes("png")


def gray_mean(page, x0, y0, x1, y1):
    pm = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
    w, s = pm.width, pm.samples
    v = [s[y * w + x] for y in range(y0, y1) for x in range(x0, x1)]
    return sum(v) / len(v)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_sign_image_and_text_on_rotated_pages(tmp_path, make_pdf, rotation):
    src = make_pdf(tmp_path / "s.pdf", pages=2, rotate=rotation)
    out = T.sign_pdf(src, str(tmp_path / "o.pdf"), [
        {"page": 1, "kind": "image", "png": half_black_png(), "rect": [300, 300, 400, 350]},
        {"page": 1, "kind": "text", "text": "王小明", "color": (0, 0, 0), "rect": [300, 400, 360, 420]},
    ])
    page = pymupdf.open(out)[1]
    # 以畫面座標檢查：左半黑、右半白、框外不受影響 → 位置與方向皆正確
    assert gray_mean(page, 305, 305, 345, 345) < 30
    assert gray_mean(page, 355, 305, 395, 345) > 225
    assert gray_mean(page, 410, 305, 450, 345) > 250
    assert gray_mean(page, 300, 400, 360, 420) < 245          # 文字在框內
    assert gray_mean(page, 300, 425, 360, 445) > 250
    assert "王小明" in page.get_text()
    assert gray_mean(pymupdf.open(out)[0], 300, 300, 400, 350) > 250   # 第 1 頁未被修改


def test_sign_requires_placements(tmp_path, pdf5):
    with pytest.raises(ValueError, match="尚未放置"):
        T.sign_pdf(pdf5, str(tmp_path / "o.pdf"), [])


def test_render_text_png_matches_metrics():
    png, w, h = T.render_text_png("2026/11/20")
    asc, desc = T.text_metrics()
    assert abs(h - 48 * (asc - desc)) < 0.01
    iw, ih = S.png_size(png)
    assert abs(iw / ih - w / h) < 0.05


def test_remove_white_background_and_crop():
    im = Image.new("RGB", (300, 200), "white")
    for x in range(100, 200):
        for y in range(90, 110):
            im.putpixel((x, y), (20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    out = Image.open(io.BytesIO(S.remove_white_background(buf.getvalue())))
    assert out.mode == "RGBA"
    assert out.width < 120 and out.height < 40                # 已裁到筆跡周圍
    assert out.getpixel((0, 0))[3] == 0                       # 白色變透明
    assert out.getpixel((out.width // 2, out.height // 2))[3] > 200


def test_signature_library(tmp_path):
    p = S.save_signature(half_black_png())
    assert os.path.dirname(p) == str(tmp_path / "signatures")
    assert S.list_signatures() == [p]


# ---------------------------------------------------------------- UI
@pytest.fixture
def page():
    from PySide6.QtWidgets import QApplication
    from pdf_master.registry import TOOLS_BY_ID
    qapp = QApplication.instance() or QApplication([])
    logs = []
    p = S.SignPage(TOOLS_BY_ID["sign"], logs.append)
    p.resize(1000, 700)
    p.logs = logs
    yield p
    p.shutdown()
    p.deleteLater()
    qapp.processEvents()


def test_signature_pad_and_typed_render():
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    pad = S.SignaturePad()
    pad.resize(400, 200)
    assert pad.is_empty()
    pad.strokes = [[QPointF(20, 100), QPointF(80, 60), QPointF(160, 120), QPointF(300, 80)]]
    img = Image.open(io.BytesIO(pad.to_png()))
    assert img.mode == "RGBA" and img.width > img.height      # 已裁切為筆跡範圍
    typed = Image.open(io.BytesIO(S.render_typed("王小明", "Microsoft JhengHei", "#1d4ed8")))
    assert typed.width > typed.height


def test_sign_page_workflow(page, tmp_path, make_pdf):
    src = make_pdf(tmp_path / "doc.pdf", pages=3)
    assert "選擇" in page.validate()
    page.load_pdf(src)
    assert page.page_list.count() == 3 and "尚未放置" in page.validate()

    sig = S.save_signature(half_black_png())
    page.reload_signatures()
    assert page.sig_list.count() == 1
    item = page.add_signature(sig)
    x0, y0, x1, y1 = item.rect_points()
    assert abs((x1 - x0) / (y1 - y0) - 2.0) < 0.01           # 保持簽名長寬比
    item.setPos(-50, 9999)                                    # 拖出頁面 → 被限制在頁面內
    assert item.pos().x() == 0 and abs(item.pos().y() + item.h - 842) < 0.01
    item.resize_to(5000)                                      # 放大也不會超出頁面
    assert item.pos().x() + item.w <= 595.01 and item.pos().y() + item.h <= 842.01

    page.add_date()
    page.copy_to_all_pages()                                  # 只複製選取的 (日期)
    page.page_list.setCurrentRow(2)
    assert len(page._items()) == 1
    page.page_list.setCurrentRow(0)
    assert len(page._items()) == 2                            # 切換頁面後項目仍保留

    placements = page.option_values()["placements"]
    assert sorted(p["page"] for p in placements) == [0, 0, 1, 2]
    assert all(not any(k.startswith("_") for k in p) for p in placements)
    out = T.sign_pdf(src, str(tmp_path / "signed.pdf"), placements)
    doc = pymupdf.open(out)
    import datetime
    today = datetime.date.today().strftime("%Y/%m/%d")
    assert all(today in pg.get_text() for pg in doc)

    page.scene.clearSelection()
    for it in page._items():
        it.setSelected(True)
    page.remove_selected()
    assert sorted(p["page"] for p in page.option_values()["placements"]) == [1, 2]


def test_sign_page_locked_pdf(page, tmp_path, pdf5):
    enc = T.protect_pdf(pdf5, str(tmp_path / "enc.pdf"), "pw")
    page.load_pdf(enc)
    assert page.pdf_path is None and "解除密碼" in page.logs[-1]
