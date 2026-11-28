"""使用教學、關於視窗、淺色主題、產品名稱、舊版簽名搬移。"""
import os

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from pdf_master import APP_NAME, help_content
from pdf_master.help_dialog import AboutDialog, HelpDialog, build_help_html
from pdf_master.registry import TOOLS


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_every_tool_has_tutorial():
    assert set(help_content.TOOL_HELP) == {t.id for t in TOOLS}
    for tid, info in help_content.TOOL_HELP.items():
        assert len(info["steps"]) >= 2 and info.get("output"), tid


def test_help_html_has_all_anchors():
    html = build_help_html()
    for anchor in ["start", "output", "faq", "keys"] + [f"tool-{t.id}" for t in TOOLS]:
        assert f'name="{anchor}"' in html, anchor


def test_help_dialog_jumps_to_tool(qapp):
    dlg = HelpDialog(None, "tool-compare")
    try:
        assert dlg.nav.currentItem().data(0x0100) == "tool-compare"
        dlg.resize(900, 600)
        dlg.show()
        qapp.processEvents()
        dlg.select("tool-compare")
        qapp.processEvents()
        assert dlg.browser.verticalScrollBar().value() > 0      # 已捲到該工具
    finally:
        dlg.close()


def test_every_page_has_help_button_and_names(qapp, monkeypatch):
    from pdf_master import app as app_module
    w = app_module.MainWindow()
    try:
        assert APP_NAME in w.windowTitle()
        for tid, page in w.tool_pages.items():
            assert any(b.text() == "❓ 使用說明" for b in page.findChildren(QPushButton)), tid
        # 淺色調色盤：對話框在 Windows 深色模式下也是白底深字
        pal = QApplication.instance().palette()
        assert pal.color(QPalette.Window).lightness() > 240 and pal.color(QPalette.WindowText).lightness() < 60
        about = AboutDialog(w)
        texts = " ".join(lbl.text() for lbl in about.findChildren(QLabel))
        assert APP_NAME in texts and f"{len(TOOLS)} 種" in texts
    finally:
        w.close()
        w.deleteLater()


def test_legacy_signatures_are_migrated(tmp_path, monkeypatch):
    from pdf_master import sign as S
    monkeypatch.delenv("PDFMASTER_SIG_DIR", raising=False)
    base = tmp_path / "Roaming" / "PDFWorkstation"
    legacy = tmp_path / "Roaming" / "PDFMaster" / "signatures"
    legacy.mkdir(parents=True)
    (legacy / "sig_1.png").write_bytes(b"png")
    monkeypatch.setattr(S.QStandardPaths, "writableLocation", staticmethod(lambda loc: str(base)))
    d = S.signature_dir()
    assert d == str(base / "signatures") and os.path.exists(os.path.join(d, "sig_1.png"))


def test_tool_tooltips_on_hover(qapp):
    from pdf_master.app import MainWindow, tool_tooltip
    w = MainWindow()
    try:
        for t in TOOLS:
            tip = w.nav.item(w.nav_rows[t.id]).toolTip()
            assert tip == tool_tooltip(t) and t.description in tip, t.id
        assert "ODA File Converter" in tool_tooltip(next(t for t in TOOLS if t.id == "dxf2pdf"))
    finally:
        w.close()
