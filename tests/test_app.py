"""主視窗冒煙測試：首頁、導覽、選項連動、驗證、任務執行中不會重複啟動。"""
import time

import pymupdf

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from pdf_master import app as app_module
from pdf_master.registry import CATEGORIES, TOOLS


@pytest.fixture
def window(monkeypatch):
    qapp = QApplication.instance() or QApplication([])
    warnings = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    monkeypatch.setattr(app_module.MainWindow, "show_result_dialog", lambda *a, **k: None)
    w = app_module.MainWindow()
    w.warnings = warnings
    yield w, qapp
    w.close()
    w.deleteLater()
    qapp.processEvents()


def wait(qapp, ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_every_tool_has_page_and_nav(window):
    w, _ = window
    assert set(w.tool_pages) == {t.id for t in TOOLS}
    assert w.stack.count() == len(TOOLS) + 1
    # 導覽：所有工具 + 每個分類標題 + 每個工具
    assert w.nav.count() == 1 + len(CATEGORIES) + len(TOOLS)
    for t in TOOLS:
        w.open_tool(t.id)
        assert w.stack.currentIndex() == w.pages[t.id]


def test_home_search_filters_cards(window):
    w, qapp = window
    w.home.resize(1000, 800)
    w.home.search.setText("Word")
    visible = [c.tool.id for _, _, cards in w.home.sections for c in cards if not c.isHidden()]
    assert set(visible) == {"word2pdf", "pdf2word"}
    w.home.search.setText("找不到的字")
    assert not w.home.empty.isHidden()


def test_conditional_options(window):
    w, _ = window
    page = w.tool_pages["split"]
    mode = page.option_widgets["mode"]
    assert not page.option_widgets["ranges"].isHidden() and page.option_widgets["chunk"].isHidden()
    mode.setCurrentIndex(mode.findData("chunks"))
    assert page.option_widgets["ranges"].isHidden() and not page.option_widgets["chunk"].isHidden()


def test_validation_blocks_run(window):
    w, _ = window
    w.run_tool("merge")
    assert "至少 2 個檔案" in w.warnings[-1]
    w.tool_pages["protect"].file_list.add_paths(["C:/a.pdf"])
    w.run_tool("protect")
    assert "密碼" in w.warnings[-1]
    assert w.worker is None


def test_double_click_while_busy_does_not_start_second_worker(window, monkeypatch):
    w, qapp = window
    calls = []
    tool = w.tool_pages["repair"].tool

    def slow(job, src):
        calls.append(src)
        time.sleep(0.4)
        return src

    monkeypatch.setattr(tool, "run", slow)
    w.tool_pages["repair"].file_list.add_paths(["C:/dummy.pdf"])
    w.run_tool("repair")
    first = w.worker
    assert not any(p.run_btn.isEnabled() for p in w.tool_pages.values())
    w.run_tool("repair")
    assert w.worker is first
    for _ in range(40):
        if w.worker is None:
            break
        wait(qapp, 50)
    assert w.worker is None and len(calls) == 1
    assert all(p.run_btn.isEnabled() for p in w.tool_pages.values())


def test_file_list_after_run_keeps_only_failures(window, tmp_path):
    w, _ = window
    files = []
    for name in ("a.pdf", "b.pdf", "c.pdf"):
        p = tmp_path / name
        p.write_bytes(b"%PDF-1.4")
        files.append(str(p))

    page = w.tool_pages["rotate"]
    w._running_page = page
    page.file_list.add_paths(files)
    w.on_done({"outputs": ["x"], "failures": [(page.file_list.paths()[1], "壞檔")], "cancelled": False})
    assert page.file_list.paths() == [page.file_list.paths()[0]] and page.file_list.paths()[0].endswith("b.pdf")

    w.on_done({"outputs": ["x"], "failures": [], "cancelled": False})
    assert page.file_list.count() == 0

    page.file_list.add_paths(files)
    w.on_done({"outputs": [], "failures": [], "cancelled": True})          # 取消：清單不變
    assert page.file_list.count() == 3

    merge = w.tool_pages["merge"]                                           # 合併類：失敗時全部保留
    w._running_page = merge
    merge.file_list.add_paths(files)
    w.on_done({"outputs": [], "failures": [("out.pdf", "失敗")], "cancelled": False})
    assert merge.file_list.count() == 3
    w.on_done({"outputs": ["out.pdf"], "failures": [], "cancelled": False})
    assert merge.file_list.count() == 0


def test_single_file_asks_for_name(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    w, _ = window
    produced = tmp_path / "report_rotated.pdf"
    produced.write_bytes(b"%PDF-1.4 out")
    w._running_page = w.tool_pages["rotate"]
    w._running_files = [str(tmp_path / "report.pdf")]
    asked = []

    def fake_save(parent, title, start, filt):
        asked.append(start)
        return str(tmp_path / "合約_最終版"), filt      # 沒打副檔名 → 自動補上 .pdf
    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)
    result = {"outputs": [str(produced)], "failures": [], "cancelled": False}
    w.ask_save_name(result)
    assert asked == [str(produced)]                         # 預設填入自動命名的結果
    assert result["outputs"] == [str(tmp_path / "合約_最終版.pdf")]
    assert (tmp_path / "合約_最終版.pdf").read_bytes() == b"%PDF-1.4 out" and not produced.exists()

    # 批次 (多個輸入)、關閉選項、取消、失敗 → 不跳視窗
    asked.clear()
    p2 = tmp_path / "b.pdf"
    p2.write_bytes(b"x")
    w._running_files = ["a.pdf", "b.pdf"]
    w.ask_save_name({"outputs": [str(p2)], "failures": [], "cancelled": False})
    w._running_files = ["b.pdf"]
    w.ask_save_name({"outputs": [str(p2)], "failures": [("x", "壞")], "cancelled": False})
    w.ask_save_name({"outputs": [str(p2)], "failures": [], "cancelled": True})
    w.ask_name.setChecked(False)
    w.ask_save_name({"outputs": [str(p2)], "failures": [], "cancelled": False})
    assert asked == [] and p2.exists()

    # 選項會記住
    from pdf_master.widgets import app_settings
    assert app_settings().value("output/ask_name", True, type=bool) is False


def test_combine_cannot_save_over_input(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    w, _ = window
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    for p in (a, b):
        doc = pymupdf.open()
        doc.new_page()
        doc.save(p)
    original = a.read_bytes()
    page = w.tool_pages["merge"]
    page.file_list.add_paths([str(a), str(b)])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *x, **k: (str(a).upper(), ""))
    w.run_tool("merge")
    assert w.worker is None and any("正在處理的檔案" in m for m in w.warnings)
    assert a.read_bytes() == original
