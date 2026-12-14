"""整理頁面：後端重組 + 縮圖頁面 UI 的編輯動作 (旋轉 / 刪除 / 空白頁 / 反轉 / 復原 / 多來源)。"""
import os

import pymupdf
import pytest

from pdf_master.pdf_tools import PDFMasterTools as T, PdfLockedError


def texts(path):
    return [p.get_text().strip() for p in pymupdf.open(path)]


# ---------------------------------------------------------------- 後端
def test_organize_reorder_rotate_blank_multi_source(tmp_path, make_pdf):
    a = make_pdf(tmp_path / "a.pdf", pages=3)
    b = make_pdf(tmp_path / "b.pdf", pages=2, size=(842, 595))
    pages = [
        {"src": b, "page": 1, "rotate": 0},
        {"src": a, "page": 2, "rotate": 90},
        {"blank": True, "width": 300, "height": 400, "rotate": 0},
        {"src": a, "page": 0, "rotate": 270},
        {"src": a, "page": 0, "rotate": 0},          # 同一頁可重複使用
    ]
    out = T.organize_pdf(pages, str(tmp_path / "o.pdf"))
    doc = pymupdf.open(out)
    assert [t.split()[1] if t else "" for t in texts(out)] == ["2", "3", "", "1", "1"]
    assert [p.rotation for p in doc] == [0, 90, 0, 270, 0]
    assert (doc[0].rect.width, doc[0].rect.height) == (842, 595)
    assert (doc[2].rect.width, doc[2].rect.height) == (300, 400)


def test_organize_adds_to_existing_rotation(tmp_path, make_pdf):
    src = make_pdf(tmp_path / "r.pdf", pages=1, rotate=90)
    out = T.organize_pdf([{"src": src, "page": 0, "rotate": 270}], str(tmp_path / "o.pdf"))
    assert pymupdf.open(out)[0].rotation == 0


def test_organize_can_overwrite_source(tmp_path, pdf5):
    T.organize_pdf([{"src": pdf5, "page": 4, "rotate": 0}, {"src": pdf5, "page": 0, "rotate": 0}], pdf5)
    assert [t.split()[1] for t in texts(pdf5)] == ["5", "1"]
    assert not os.path.exists(pdf5 + ".tmp")


def test_organize_errors(tmp_path, pdf5):
    with pytest.raises(ValueError, match="至少要保留"):
        T.organize_pdf([], str(tmp_path / "o.pdf"))
    with pytest.raises(ValueError, match="沒有第 9 頁"):
        T.organize_pdf([{"src": pdf5, "page": 8, "rotate": 0}], str(tmp_path / "o.pdf"))
    enc = T.protect_pdf(pdf5, str(tmp_path / "enc.pdf"), "pw")
    with pytest.raises(PdfLockedError):
        T.organize_pdf([{"src": enc, "page": 0, "rotate": 0}], str(tmp_path / "o.pdf"))
    assert not os.path.exists(tmp_path / "o.pdf") and not os.path.exists(tmp_path / "o.pdf.tmp")


def test_render_thumbnail_size(pdf5):
    doc = pymupdf.open(pdf5)
    w, h, stride, data = T.render_thumbnail(doc, 0, 180)
    assert max(w, h) in (179, 180, 181) and len(data) == stride * h


# ---------------------------------------------------------------- UI
@pytest.fixture
def page(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from pdf_master.organize import OrganizePage
    from pdf_master.registry import TOOLS_BY_ID
    qapp = QApplication.instance() or QApplication([])
    logs = []
    p = OrganizePage(TOOLS_BY_ID["organize"], logs.append)
    p.logs = logs
    p.qapp = qapp
    yield p
    p.shutdown()
    p.deleteLater()
    qapp.processEvents()


def order(p):
    return [("blank" if s.get("blank") else (os.path.basename(s["src"]), s["page"] + 1), s["rotate"])
            for s in p.specs()]


def select(p, *rows):
    p.grid.clearSelection()
    for r in rows:
        p.grid.item(r).setSelected(True)


def test_ui_edit_actions_and_undo(page, tmp_path, make_pdf):
    a = make_pdf(tmp_path / "a.pdf", pages=3)
    page.add_files([a])
    assert page.grid.count() == 3 and "共 3 頁" in page.lbl_count.text()

    select(page, 0, 2)
    page.rotate_selected(90)
    assert [r for _, r in order(page)] == [90, 0, 90]

    select(page, 1)
    page.delete_selected()
    assert order(page) == [(("a.pdf", 1), 90), (("a.pdf", 3), 90)]

    select(page, 0)
    page.insert_blank()
    assert order(page)[1] == ("blank", 0)
    blank = page.specs()[1]
    assert (blank["width"], blank["height"]) == (842, 595)     # 參考前一頁「旋轉後」的尺寸

    page.reverse()
    assert order(page) == [(("a.pdf", 3), 90), ("blank", 0), (("a.pdf", 1), 90)]

    for expected in ([(("a.pdf", 1), 90), ("blank", 0), (("a.pdf", 3), 90)],    # 復原反轉
                     [(("a.pdf", 1), 90), (("a.pdf", 3), 90)],                  # 復原空白頁
                     [(("a.pdf", 1), 90), (("a.pdf", 2), 0), (("a.pdf", 3), 90)],
                     [(("a.pdf", 1), 0), (("a.pdf", 2), 0), (("a.pdf", 3), 0)],
                     []):
        page.undo()
        assert order(page) == expected
    assert not page.buttons["undo"].isEnabled()


def test_ui_multi_source_and_output(page, tmp_path, make_pdf):
    a = make_pdf(tmp_path / "a.pdf", pages=2)
    b = make_pdf(tmp_path / "b.pdf", pages=2)
    page.add_files([a])
    page.add_files([b], at=1)                              # 拖放到第 1 頁之後
    assert [o[0] for o in order(page)] == [("a.pdf", 1), ("b.pdf", 1), ("b.pdf", 2), ("a.pdf", 2)]
    assert page.input_files() == [os.path.normpath(a), os.path.normpath(b)]
    assert page.default_output_path().endswith("a_organized.pdf")
    pages = page.option_values()["pages"]
    assert all(not any(k.startswith("_") for k in s) for s in pages)
    out = T.organize_pdf(pages, str(tmp_path / "o.pdf"))
    assert len(pymupdf.open(out)) == 4

    page.clear()
    assert page.validate() and page.grid.count() == 0
    page.undo()
    assert page.grid.count() == 4                           # 清空也能復原


def test_ui_locked_file_is_reported(page, tmp_path, pdf5):
    enc = T.protect_pdf(pdf5, str(tmp_path / "enc.pdf"), "pw")
    page.add_files([enc])
    assert page.grid.count() == 0 and "解除密碼" in page.logs[-1]


def test_ui_thumbnails_load(page, tmp_path, make_pdf):
    from PySide6.QtCore import QEventLoop, QTimer
    a = make_pdf(tmp_path / "a.pdf", pages=4)
    page.add_files([a])
    for _ in range(100):
        if len(page.thumbs) == 4:
            break
        loop = QEventLoop()
        QTimer.singleShot(30, loop.quit)
        loop.exec()
    assert len(page.thumbs) == 4
    page.grid.resize(700, 500)
    page.grid.grab()                                       # 實際繪製一次 (含旋轉、空白頁、來源標記)
    select(page, 0)
    page.rotate_selected(90)
    page.insert_blank()
    page.add_files([make_pdf(tmp_path / "b.pdf", pages=1)])
    page.grid.grab()


def test_ui_drag_reorder_is_undoable(page, tmp_path, make_pdf):
    from PySide6.QtCore import QModelIndex
    page.add_files([make_pdf(tmp_path / "a.pdf", pages=3)])
    # 拖曳排序在 QListWidget 內部即是 moveRow；確認會記錄到復原堆疊
    assert page.grid.model().moveRow(QModelIndex(), 0, QModelIndex(), 3)
    assert [s["page"] for s in page.specs()] == [1, 2, 0]
    page.undo()
    assert [s["page"] for s in page.specs()] == [0, 1, 2]



def test_ui_page_buttons(page, tmp_path, make_pdf, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QStyleOptionViewItem
    from pdf_master import organize
    from pdf_master.organize import BOX, PageDelegate
    page.add_files([make_pdf(tmp_path / "a.pdf", pages=3)])
    page.grid.resize(700, 500)
    opened = []
    monkeypatch.setattr(organize.PreviewDialog, "exec", lambda self: opened.append(self.windowTitle()))

    def click(row, which):
        idx = page.grid.model().index(row, 0)
        opt = QStyleOptionViewItem()
        opt.rect = page.grid.visualRect(idx)
        rect = PageDelegate._buttons(opt.rect)[which]
        pos = QPointF(rect.center())
        for t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            ev = QMouseEvent(t, pos, pos, Qt.LeftButton, Qt.LeftButton if t == QEvent.MouseButtonPress else Qt.NoButton,
                             Qt.NoModifier)
            assert page.delegate.editorEvent(ev, page.grid.model(), opt, idx)

    # 三顆鈕都在縮圖範圍內、不重疊
    rects = PageDelegate._buttons(page.grid.visualRect(page.grid.model().index(0, 0)))
    box = BOX.translated(page.grid.visualRect(page.grid.model().index(0, 0)).topLeft())
    assert len(rects) == 3 and all(box.contains(r) for r in rects)
    assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])

    click(1, 0)                                   # 🔍 預覽
    assert opened == ["a.pdf － 原第 2 頁"]
    click(1, 1)                                   # ↻ 旋轉
    assert page.specs()[1]["rotate"] == 90
    click(0, 2)                                   # ✕ 刪除
    assert [s["page"] for s in page.specs()] == [1, 2]
    page.grid.grab()

    page.buttons["clear"].click()
    assert page.grid.count() == 0 and not page.buttons["clear"].isEnabled()
