"""OCR：文字合併規則、可搜尋 PDF (含旋轉頁)、文字檔、略過已有文字的頁面、圖片輸入。"""
import pymupdf
import pytest

from pdf_master import ocr

HAS_OCR = bool(ocr.available_languages())
needs_ocr = pytest.mark.skipif(not HAS_OCR, reason="這台電腦沒有 Windows OCR 語言")


def test_join_words_spacing():
    assert ocr.join_words(["租", "金", "每", "月"]) == "租金每月"
    assert ocr.join_words(["Invoice", "Number", "INV-01"]) == "Invoice Number INV-01"
    assert ocr.join_words(["金額", "NT$", "25,000", "元"]) == "金額NT$ 25,000元"


def test_group_segments_splits_far_apart_words():
    W = ocr.Word
    line = [W("姓", 0, 0, 10, 10), W("名", 10, 0, 10, 10), W("王", 100, 0, 10, 10)]
    segs = ocr.group_segments(line)
    assert [s.text for s in segs] == ["姓名", "王"]
    assert (segs[0].x, segs[0].w) == (0, 20)


def test_merge_latin_replaces_only_non_cjk_lines():
    W = ocr.Word
    zh = [[W("租", 0, 0, 10, 10), W("金", 10, 0, 10, 10)], [W("Ⅰ", 0, 20, 5, 10), W("NV", 5, 20, 20, 10)]]
    en = [[W("??", 0, 0, 20, 10)], [W("INV", 0, 20, 25, 10)]]
    merged = ocr.merge_latin(zh, en)
    assert merged[0] is zh[0] and merged[1] is en[1]


def make_scan(path, rotation=0, lines=None):
    """模擬掃描檔：頁面只有一張圖片，沒有文字層"""
    lines = lines or [("房屋租賃契約書", 20), ("第三條 租金每月新臺幣貳萬伍仟元整", 12),
                      ("Invoice Number INV-2026-0042", 12)]
    src = pymupdf.open()
    pg = src.new_page()
    font = pymupdf.Font("cjk")
    pg.insert_font(fontname="cjk", fontbuffer=font.buffer)
    y = 100
    for text, size in lines:
        pg.insert_text((60, y), text, fontname="cjk", fontsize=size)
        y += 45
    pix = pg.get_pixmap(dpi=200)
    out = pymupdf.open()
    if rotation:
        p = out.new_page(width=pg.rect.height, height=pg.rect.width)
        p.insert_image(p.rect, pixmap=pix, rotate=rotation)
        p.set_rotation(rotation)
    else:
        p = out.new_page(width=pg.rect.width, height=pg.rect.height)
        p.insert_image(p.rect, pixmap=pix)
    out.save(path)
    return str(path)


@needs_ocr
@pytest.mark.parametrize("rotation", [0, 90, 270])
def test_searchable_pdf_text_at_right_place(tmp_path, rotation):
    src = make_scan(tmp_path / f"scan{rotation}.pdf", rotation)
    out = ocr.ocr_pdf(src, str(tmp_path / "out.pdf"))[0]
    page = pymupdf.open(out)[0]
    text = page.get_text()
    assert "租金每月" in text and "INV-2026-0042" in text
    hit = page.search_for("租金每月")[0] * page.rotation_matrix   # 轉為畫面座標
    # 原文「第三條 租金…」在 (60, 145) 一行：搜尋結果應落在該行
    assert 80 < hit.x0 < 130 and 125 < hit.y0 < 150
    assert not page.get_images() == []                          # 原本的掃描影像仍在


@needs_ocr
def test_txt_output_and_images(tmp_path):
    src = make_scan(tmp_path / "a.pdf")
    pix = pymupdf.open(src)[0].get_pixmap(dpi=200)
    png = tmp_path / "photo.png"
    pix.save(png)
    outs = ocr.ocr_pdf(str(png), None, str(tmp_path / "photo.txt"))
    body = open(outs[0], encoding="utf-8-sig").read()
    assert "房屋租賃契約書" in body


@needs_ocr
def test_skips_pages_with_text(tmp_path):
    digital = pymupdf.open()
    digital.new_page().insert_text((72, 72), "This page already has a real text layer. " * 3)
    digital.save(tmp_path / "digital.pdf")
    with pytest.raises(ValueError, match="已經有文字"):
        ocr.ocr_pdf(str(tmp_path / "digital.pdf"), str(tmp_path / "x.pdf"))
    assert not (tmp_path / "x.pdf").exists() and not (tmp_path / "x.pdf.part").exists()
    # 混合：1 頁有文字 + 1 頁掃描 → 只辨識掃描頁
    mixed = pymupdf.open(tmp_path / "digital.pdf")
    mixed.insert_pdf(pymupdf.open(make_scan(tmp_path / "s.pdf")))
    mixed.save(tmp_path / "mixed.pdf")
    logs = []
    out = ocr.ocr_pdf(str(tmp_path / "mixed.pdf"), str(tmp_path / "m.pdf"), progress_cb=logs.append)[0]
    assert "租金" in pymupdf.open(out)[1].get_text()
    assert any("已略過" in i.get("message", "") for i in logs)


def test_requires_an_output():
    with pytest.raises(ValueError, match="輸出格式"):
        ocr.ocr_pdf("x.pdf", None, None)
