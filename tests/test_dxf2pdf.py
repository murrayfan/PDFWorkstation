"""CAD (DXF) 轉 PDF：向量輸出、配置頁、中文字型、顏色與紙張選項。"""
import ezdxf
import pymupdf
import pytest

from pdf_master import dxf2pdf as D


def make_dxf(path, cjk=True, paper=True):
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (4000, 0), (4000, 2000), (0, 2000)], close=True, dxfattribs={"color": 7})
    msp.add_circle((2000, 1000), 600, dxfattribs={"color": 1, "layer": "圓"})
    msp.add_text("平面圖 Plan" if cjk else "Plan", height=150).set_placement((200, 200))
    if paper:
        psp = doc.paperspace("Layout1")
        psp.add_line((20, 20), (380, 260))
        psp.add_text("TITLE", height=5).set_placement((30, 30))
    doc.saveas(path)
    return str(path)


def ink(page, rect=None):
    pix = page.get_pixmap(dpi=40, clip=rect)
    s = pix.samples
    return sum(1 for i in range(0, len(s), pix.n) if s[i] < 128) / (pix.width * pix.height)


def test_model_space_vector_pdf(tmp_path):
    src = make_dxf(tmp_path / "a.dxf", paper=False)
    out = D.dxf_to_pdf(src, str(tmp_path / "a.pdf"))
    doc = pymupdf.open(out)
    assert doc.page_count == 1
    w, h = doc[0].rect.width, doc[0].rect.height
    assert w > h and abs(w - 420 / 25.4 * 72) < 3          # A3 橫向
    assert doc[0].get_drawings()                              # 向量線條，不是點陣圖
    assert not doc[0].get_images()


def test_auto_uses_paper_layout_and_all_adds_model(tmp_path):
    src = make_dxf(tmp_path / "b.dxf")
    auto = pymupdf.open(D.dxf_to_pdf(src, str(tmp_path / "auto.pdf")))
    assert auto.page_count == 1                               # 只輸出配置頁
    both = pymupdf.open(D.dxf_to_pdf(src, str(tmp_path / "all.pdf"), layouts="all"))
    assert both.page_count == 2
    assert [t[1] for t in both.get_toc()] == ["模型空間", "Layout1"]


def test_cjk_text_uses_chinese_font(tmp_path):
    src = make_dxf(tmp_path / "c.dxf", paper=False)
    doc = ezdxf.readfile(src)
    font = D._ensure_cjk_fonts(doc)
    if not font:
        pytest.skip("系統沒有中文字型")
    assert doc.styles.get("Standard").dxf.font == font
    assert D._ensure_cjk_fonts(ezdxf.readfile(make_dxf(tmp_path / "e.dxf", cjk=False, paper=False))) is None


def test_black_background_and_fit_page(tmp_path):
    src = make_dxf(tmp_path / "d.dxf", paper=False)
    dark = pymupdf.open(D.dxf_to_pdf(src, str(tmp_path / "dark.pdf"), background="black"))
    assert ink(dark[0]) > 0.9
    fit = pymupdf.open(D.dxf_to_pdf(src, str(tmp_path / "fit.pdf"), page_size="fit"))
    r = fit[0].rect
    content_ratio = 2000 / 4000
    inner = (r.height - 2 * D.MARGIN_MM * 72 / 25.4) / (r.width - 2 * D.MARGIN_MM * 72 / 25.4)
    assert abs(inner - content_ratio) < 0.02
    a4p = pymupdf.open(D.dxf_to_pdf(src, str(tmp_path / "a4.pdf"), page_size="A4", orientation="portrait"))
    assert a4p[0].rect.height > a4p[0].rect.width


def test_empty_and_dwg_errors(tmp_path, monkeypatch):
    empty = tmp_path / "empty.dxf"
    ezdxf.new().saveas(empty)
    with pytest.raises(ValueError, match="沒有任何"):
        D.dxf_to_pdf(str(empty), str(tmp_path / "x.pdf"))

    from ezdxf.addons import odafc
    monkeypatch.setattr(odafc, "is_installed", lambda: False)
    dwg = tmp_path / "a.dwg"
    dwg.write_bytes(b"AC1032")
    with pytest.raises(ValueError, match="ODA File Converter"):
        D.dxf_to_pdf(str(dwg), str(tmp_path / "y.pdf"))
