"""比較 PDF：文字差異 (中英、跨頁、旋轉頁座標)、視覺差異、報告輸出、比較頁面 UI。"""
import pymupdf
import pytest

from pdf_master import compare as C


def build(path, pages, rotate=0):
    doc = pymupdf.open()
    font = pymupdf.Font("cjk")
    for lines in pages:
        page = doc.new_page()
        page.insert_font(fontname="cjk", fontbuffer=font.buffer)
        for i, text in enumerate(lines):
            page.insert_text((60, 80 + 22 * i), text, fontname="cjk", fontsize=12)
        if rotate:
            page.set_rotation(rotate)
    doc.save(str(path))
    return str(path)


A = [["合約編號：A-2026-001", "甲方：王小明", "租金每月新台幣 25,000 元整。",
      "The tenant shall pay rent on the first day of each month."],
     ["第二條 押金為兩個月租金。", "違約金另計。", "本合約一式兩份。"]]
B = [["合約編號：A-2026-001", "甲方：王大明", "租金每月新台幣 28,000 元整。",
      "The tenant shall pay rent on the fifth day of each month."],
     ["第二條 押金為兩個月租金。", "本合約一式兩份。", "雙方應遵守相關法令。"]]


@pytest.fixture
def pair(tmp_path):
    return build(tmp_path / "a.pdf", A), build(tmp_path / "b.pdf", B)


def test_text_diff_finds_each_change(pair):
    r = C.compare_pdfs(*pair)
    found = {(c["type"], c["a_text"], c["b_text"]) for c in r["changes"]}
    assert ("changed", "小", "大") in found                   # 中文逐字比對
    assert ("changed", "25", "28") in found
    assert ("changed", "first", "fifth") in found             # 英文逐詞比對
    assert ("removed", "違約金另計。", "") in found
    assert ("added", "", "雙方應遵守相關法令。") in found
    assert r["stats"] == {"removed": 1, "added": 1, "changed": 3, "visual": 0}
    added = next(c for c in r["changes"] if c["type"] == "added")
    assert added["b_page"] == 1 and added["a_page"] == 1       # 定位到前後文所在頁


def test_identical_documents(tmp_path, pdf5):
    r = C.compare_pdfs(pdf5, pdf5)
    assert r["changes"] == [] and C.summary_text(r["stats"]) == "兩份文件內容相同"


def test_whitespace_and_line_breaks_ignored(tmp_path):
    a = build(tmp_path / "a.pdf", [["Hello world, this is", "a test."]])
    b = build(tmp_path / "b.pdf", [["Hello  world, this", "is a test"]])
    assert C.compare_pdfs(a, b)["changes"] == []


def test_rotated_page_rects_are_visual(tmp_path):
    a = build(tmp_path / "a.pdf", [["王小明"]])
    b = build(tmp_path / "b.pdf", [["王大明"]], rotate=90)
    c = C.compare_pdfs(a, b)["changes"][0]
    page = pymupdf.open(tmp_path / "b.pdf")[0]
    x0, y0, x1, y1 = c["b"][0][1]
    assert page.rect.contains(pymupdf.Rect(x0, y0, x1, y1))
    # 旋轉 90° 後原本水平的文字變成垂直排列：框應窄而高、位於頁面右側
    assert x0 > page.rect.width / 2 and (y1 - y0) > (x1 - x0) * 0.7


def test_scanned_pdf_text_mode_suggests_visual(tmp_path, png):
    from pdf_master.pdf_tools import PDFMasterTools as T
    scan = T.images_to_pdf([png], str(tmp_path / "scan.pdf"))
    with pytest.raises(ValueError, match="視覺比對"):
        C.compare_pdfs(scan, scan)


def test_visual_diff_locates_region(tmp_path):
    def make(path, extra):
        doc = pymupdf.open()
        page = doc.new_page()
        page.draw_rect(pymupdf.Rect(50, 50, 250, 150), color=None, fill=(0.2, 0.2, 0.2))
        if extra:
            page.draw_rect(pymupdf.Rect(300, 500, 400, 560), color=None, fill=(0, 0, 0))
        doc.new_page()
        doc.save(str(path))
        return str(path)
    a, b = make(tmp_path / "a.pdf", False), make(tmp_path / "b.pdf", True)
    r = C.compare_pdfs(a, b, mode="visual")
    assert r["stats"]["visual"] == 1
    box = pymupdf.Rect(r["changes"][0]["b"][0][1])
    assert box.intersects(pymupdf.Rect(300, 500, 400, 560))
    assert not box.intersects(pymupdf.Rect(60, 60, 240, 140))


def test_visual_extra_page(tmp_path, make_pdf):
    a = make_pdf(tmp_path / "a.pdf", pages=2)
    b = make_pdf(tmp_path / "b.pdf", pages=3)
    r = C.compare_pdfs(a, b, mode="visual")
    assert r["stats"]["added"] == 1 and r["stats"]["visual"] == 0


def test_report_layout_and_highlights(tmp_path, pair):
    out = C.compare_report(*pair, str(tmp_path / "report.pdf"))
    doc = pymupdf.open(out)
    assert len(doc) == 1 + 2                                   # 摘要 + 2 組並排頁
    summary = doc[0].get_text()
    assert "PDF 比較報告" in summary and "修改 3 處" in summary and "first" in summary
    side = doc[1]
    assert side.rect.width > 2 * 595
    assert "王小明" in side.get_text() and "王大明" in side.get_text()


def test_report_with_rotated_and_extra_page(tmp_path):
    a = build(tmp_path / "a.pdf", [["第一頁"]])
    b = build(tmp_path / "b.pdf", [["第一頁"], ["新的一頁"]], rotate=90)
    out = C.compare_report(a, b, str(tmp_path / "r.pdf"))
    doc = pymupdf.open(out)
    assert len(doc) == 3 and "此版本沒有這一頁" in doc[2].get_text()


# ---------------------------------------------------------------- UI
def test_compare_page_flow(tmp_path, pair):
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    from pdf_master.compare_page import ComparePage
    from pdf_master.registry import TOOLS_BY_ID
    qapp = QApplication.instance() or QApplication([])
    logs = []
    page = ComparePage(TOOLS_BY_ID["compare"], logs.append)
    page.resize(1200, 800)
    try:
        assert page.validate() and not page.b_compare.isEnabled()
        page.slot_a.set_path(pair[0])
        page.slot_b.set_path(pair[1])
        assert page.validate() is None and page.b_compare.isEnabled()
        assert page.default_output_path().endswith("比較報告_a_vs_b.pdf")
        page.start_compare()
        for _ in range(200):
            if page.result is not None and page.worker is None:
                break
            loop = QEventLoop()
            QTimer.singleShot(25, loop.quit)
            loop.exec()
        assert page.result is not None and page.change_list.count() == 5
        assert "修改 3 處" in page.lbl_summary.text()

        last = page.change_list.count() - 1                     # 第 2 頁的變更
        page.change_list.setCurrentRow(last)
        assert page.pane_a.current == 1 and page.pane_b.current == 1
        page.pane_a.step(-1)                                    # 同步翻頁
        assert page.pane_b.current == 0
        page.chk_sync.setChecked(False)
        page.pane_a.step(1)
        assert page.pane_b.current == 0

        page.swap()                                             # 對調後需重新比較
        assert page.result is None and page.change_list.count() == 0
    finally:
        page.shutdown()
        page.deleteLater()
        qapp.processEvents()
