import os
import time

import pymupdf
import pytest
from pypdf import PdfReader

from pdf_master.pdf_tools import PDFMasterTools as T, parse_page_range


# ---------------------------------------------------------------- 頁碼範圍
@pytest.mark.parametrize("text, expected", [
    ("1-3, 5, 8-10", [1, 2, 3, 5, 8, 9, 10]),
    ("3-1", [1, 2, 3]),            # 反向範圍視同正向
    ("8-99", [8, 9, 10]),          # 超出頁數會夾限
    ("2，4", [2, 4]),              # 全形逗號
    ("abc, 0, 11", []),            # 無效片段忽略
])
def test_parse_page_range(text, expected):
    assert parse_page_range(text, 10) == expected


def test_parse_page_range_huge_range_is_fast():
    t = time.perf_counter()
    parse_page_range("1-50000000", 5)
    assert time.perf_counter() - t < 0.1


# ---------------------------------------------------------------- 合併 / 分割
def test_merge(tmp_path, pdf5, make_pdf):
    other = make_pdf(tmp_path / "land.pdf", pages=2, size=(842, 595))
    out = T.merge_pdfs([pdf5, other], str(tmp_path / "merged.pdf"))
    assert len(PdfReader(out).pages) == 7


def test_merge_encrypted_gives_friendly_error(tmp_path, pdf5):
    enc = T.protect_pdf(pdf5, str(tmp_path / "enc.pdf"), "pw")
    with pytest.raises(ValueError, match="解除密碼"):
        T.merge_pdfs([pdf5, enc], str(tmp_path / "m.pdf"))


def test_split_all_pages(tmp_path, pdf5):
    assert len(T.split_pdf(pdf5, str(tmp_path / "split"), "all_pages")) == 5


def test_split_range_filename_is_clean(tmp_path, pdf5):
    files = T.split_pdf(pdf5, str(tmp_path / "split"), "range", "4, 1-2, abc")
    assert os.path.basename(files[0]) == "src_extracted_1-2_4.pdf"
    assert len(PdfReader(files[0]).pages) == 3


# ---------------------------------------------------------------- 轉換
def test_pdf_to_word(tmp_path, pdf5):
    out = T.pdf_to_word(pdf5, str(tmp_path / "w.docx"))
    assert os.path.getsize(out) > 1000


@pytest.mark.parametrize("fmt", ["png", "jpg"])
def test_pdf_to_images(tmp_path, pdf5, fmt):
    files = T.pdf_to_images(pdf5, str(tmp_path / "imgs"), fmt, 72)
    assert len(files) == 5 and all(f.endswith(fmt) for f in files)


def test_images_to_pdf(tmp_path, png, big_jpg):
    out = T.images_to_pdf([png, big_jpg], str(tmp_path / "imgs.pdf"))
    assert len(pymupdf.open(out)) == 2


# ---------------------------------------------------------------- 旋轉 / 頁碼 / 壓縮
def test_rotate(tmp_path, pdf5):
    out = T.rotate_pdf(pdf5, str(tmp_path / "rot.pdf"), 90)
    assert pymupdf.open(out)[0].rotation == 90


@pytest.mark.parametrize("style, expected", [("number_total", "3 / 5"), ("simple", "第 3 頁")])
def test_page_numbers_text(tmp_path, pdf5, style, expected):
    out = T.add_page_numbers(pdf5, str(tmp_path / "num.pdf"), style)
    assert expected in pymupdf.open(out)[2].get_text()


@pytest.mark.parametrize("level", ["low", "recommended", "extreme"])
def test_compress_shrinks_scanned_pdf(tmp_path, noisy_jpg, level):
    src = T.images_to_pdf([noisy_jpg], str(tmp_path / "scan.pdf"), page_size="A4")  # 約 300 DPI
    out = T.compress_pdf(src, str(tmp_path / f"c_{level}.pdf"), level=level)
    assert os.path.getsize(out) < os.path.getsize(src) * 0.8


def test_compress_never_grows(tmp_path, pdf5):
    out = T.compress_pdf(pdf5, str(tmp_path / "c.pdf"))
    assert os.path.getsize(out) <= os.path.getsize(pdf5)
    assert "Page 1" in pymupdf.open(out)[0].get_text()


# ---------------------------------------------------------------- 浮水印
def test_watermark_cjk_is_embedded(tmp_path, pdf5):
    out = T.add_watermark(pdf5, str(tmp_path / "wm.pdf"), "機密文件 CONFIDENTIAL")
    assert "機密文件" in pymupdf.open(out)[0].get_text()


def test_watermark_font_is_subset(tmp_path, pdf5):
    out = T.add_watermark(pdf5, str(tmp_path / "wm.pdf"), "機密文件 CONFIDENTIAL")
    assert os.path.getsize(out) - os.path.getsize(pdf5) < 200_000


# ---------------------------------------------------------------- 加密 / 解密
def test_protect_uses_aes(tmp_path, pdf5):
    out = T.protect_pdf(pdf5, str(tmp_path / "p.pdf"), "secret")
    enc = PdfReader(out).trailer["/Encrypt"]
    assert enc["/V"] >= 4 and "/CF" in enc  # V>=4 為 AES，V=2 為 RC4


def test_protect_unlock_roundtrip_with_spaces(tmp_path, pdf5):
    pwd = " pw 帶空白 "
    enc = T.protect_pdf(pdf5, str(tmp_path / "p.pdf"), pwd)
    doc = pymupdf.open(enc)
    assert doc.needs_pass and doc.authenticate(pwd)
    out = T.unlock_pdf(enc, str(tmp_path / "u.pdf"), pwd)
    assert not PdfReader(out).is_encrypted


def test_protect_already_encrypted_gives_chinese_error(tmp_path, pdf5):
    enc = T.protect_pdf(pdf5, str(tmp_path / "p.pdf"), "a")
    with pytest.raises(ValueError, match="解除密碼"):
        T.protect_pdf(enc, str(tmp_path / "p2.pdf"), "b")


def test_unlock_wrong_password(tmp_path, pdf5):
    enc = T.protect_pdf(pdf5, str(tmp_path / "p.pdf"), "right")
    with pytest.raises(ValueError):
        T.unlock_pdf(enc, str(tmp_path / "u.pdf"), "wrong")
