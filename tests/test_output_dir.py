"""共用輸出位置 (所有工具)、Excel 轉 PDF 新選項 (引擎 / 防折行 / 隱藏工作表)。"""
import os
import time

import openpyxl
import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from pdf_master.widgets import OutputDirSelector


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def wait_until(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        loop = QEventLoop()
        QTimer.singleShot(30, loop.quit)
        loop.exec()
    return cond()


# ---------------------------------------------------------------- 選擇器
def test_selector_default_recent_and_persist(qapp, tmp_path):
    sel = OutputDirSelector()
    assert sel.out_dir() is None                              # 預設：與原始檔相同資料夾
    dirs = [str(tmp_path / f"d{i}") for i in range(7)]
    for d in dirs:
        sel.set_dir(d)
    assert sel.out_dir() == dirs[-1]
    assert sel.recent == list(reversed(dirs))[:5]             # 最近 5 個，最新在前
    sel.set_dir(dirs[4])                                      # 重複選擇 → 移到最前面，不重複
    assert sel.recent[0] == dirs[4] and len(set(sel.recent)) == 5
    again = OutputDirSelector()                               # 重新開啟程式仍記得
    assert again.out_dir() == dirs[4] and again.recent == sel.recent
    again.set_dir("")
    assert OutputDirSelector().out_dir() is None


def test_selector_pick_cancel_keeps_previous(qapp, tmp_path, monkeypatch):
    sel = OutputDirSelector()
    sel.set_dir(str(tmp_path))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: "")
    sel.combo.setCurrentIndex(sel.combo.findData(OutputDirSelector.PICK))
    sel._on_activated(sel.combo.currentIndex())
    assert sel.out_dir() == str(tmp_path)
    new = tmp_path / "picked"
    new.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(new))
    sel.combo.setCurrentIndex(sel.combo.findData(OutputDirSelector.PICK))
    sel._on_activated(sel.combo.currentIndex())
    assert sel.out_dir() == str(new)


# ---------------------------------------------------------------- 主視窗整合
@pytest.fixture
def window(qapp, monkeypatch):
    from pdf_master import app as app_module
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    monkeypatch.setattr(app_module.MainWindow, "show_result_dialog", lambda *a, **k: None)
    w = app_module.MainWindow()
    w.warnings = warnings
    yield w
    w.close()
    w.deleteLater()
    qapp.processEvents()


def test_tools_write_to_selected_folder(window, tmp_path, pdf5):
    out = tmp_path / "out"
    out.mkdir()
    window.output_dir.set_dir(str(out))
    window.tool_pages["rotate"].file_list.add_paths([pdf5])
    window.run_tool("rotate")
    assert wait_until(lambda: window.worker is None)
    assert os.listdir(out) == ["src_rotated.pdf"]
    assert not os.path.exists(os.path.join(os.path.dirname(pdf5), "src_rotated.pdf"))

    split = window.tool_pages["split"]                        # 輸出「資料夾」類的工具
    split.file_list.add_paths([pdf5])
    split.option_widgets["mode"].setCurrentIndex(split.option_widgets["mode"].findData("every"))
    window.run_tool("split")
    assert wait_until(lambda: window.worker is None)
    assert os.path.isdir(out / "src_split")


def test_combine_tool_dialog_starts_in_selected_folder(window, tmp_path, pdf5, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    window.output_dir.set_dir(str(out))
    seen = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda parent, title, start, filt: (seen.append(start) or "", ""))   # 模擬按「取消」
    window.tool_pages["merge"].file_list.add_paths([pdf5, str(tmp_path / "second.pdf")])
    window.run_tool("merge")
    assert seen and seen[0] == os.path.join(str(out), "merged.pdf")


def test_missing_output_folder_is_reported(window, tmp_path, pdf5):
    gone = tmp_path / "gone"
    gone.mkdir()
    window.output_dir.set_dir(str(gone))
    gone.rmdir()
    window.tool_pages["rotate"].file_list.add_paths([pdf5])
    window.run_tool("rotate")
    assert "輸出資料夾不存在" in window.warnings[-1] and window.worker is None


# ---------------------------------------------------------------- Excel 新選項
@pytest.fixture
def hidden_xlsx(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.title = "可見"
    wb.active.append(["a", 1])
    hidden = wb.create_sheet("隱藏")
    hidden.append(["b", 2])
    hidden.sheet_state = "hidden"
    path = tmp_path / "book.xlsx"
    wb.save(path)
    return str(path)


def run_excel(files, opts, out_dir):
    from pdf_master.registry import TOOLS_BY_ID, default_options
    from pdf_master.worker import ToolWorker
    tool = TOOLS_BY_ID["excel2pdf"]
    w = ToolWorker(tool, files, default_options(tool) | opts, out_dir=out_dir)
    result = {}
    w.done.connect(result.update)
    w.run()
    return result


def test_excel_include_hidden_sheets(qapp, tmp_path, hidden_xlsx):
    r = run_excel([hidden_xlsx], {"engine": "builtin"}, str(tmp_path / "a"))
    assert len(r["outputs"]) == 1
    r = run_excel([hidden_xlsx], {"engine": "builtin", "include_hidden": True}, str(tmp_path / "b"))
    assert len(r["outputs"]) == 2 and all(os.path.dirname(p) == str(tmp_path / "b") for p in r["outputs"])


def test_excel_options_are_passed(qapp, tmp_path, hidden_xlsx, monkeypatch):
    from pdf_master import excel_converter
    seen = {}
    monkeypatch.setattr(excel_converter.ExcelConverter, "convert_file",
                        staticmethod(lambda **kw: (seen.update(kw), [])[1]))
    run_excel([hidden_xlsx], {"engine": "builtin", "no_wrap": False, "include_hidden": True}, None)
    assert seen["engine"] == "builtin" and seen["no_wrap"] is False and seen["include_hidden"] is True


def test_excel_engine_without_excel_is_friendly(qapp, tmp_path, hidden_xlsx, monkeypatch):
    from pdf_master import excel_converter
    monkeypatch.setattr(excel_converter.ExcelConverter, "is_excel_installed", staticmethod(lambda: False))
    r = run_excel([hidden_xlsx], {"engine": "com"}, str(tmp_path))
    assert "沒有安裝 Microsoft Excel" in r["failures"][0][1]
