"""主視窗：首頁工具格 + 分類導覽 + 由工具註冊表自動產生的工具頁 + 日誌區。"""
import html
import os
import sys
from typing import Dict, List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSplitter, QStackedWidget,
    QVBoxLayout, QWidget,
)

from . import APP_ID, APP_NAME, APP_NAME_EN, APP_TAGLINE
from .registry import CATEGORIES, TOOLS, Tool
from .help_dialog import AboutDialog, show_help
from .styles import build_stylesheet, light_palette
from .compare_page import ComparePage
from .organize import OrganizePage
from .sign import SignPage
from .tool_page import PAGE_PAD, ToolPage
from .jobs import replace_file, same_file
from .widgets import OutputDirSelector, app_settings
from .worker import ToolWorker

HOME = "__home__"


# ============================================================================
#  首頁工具卡
# ============================================================================

def tool_tooltip(tool: Tool) -> str:
    """滑鼠停留時顯示的功能說明 (名稱、說明、注意事項)"""
    parts = [f"<b>{html.escape(tool.icon)} {html.escape(tool.name)}</b>", html.escape(tool.description)]
    if tool.tip:
        parts.append(f"<span style='color:#cbd5e1'>💡 {html.escape(tool.tip)}</span>")
    return "<p style='white-space:normal; width:320px'>" + "<br>".join(parts) + "</p>"


class ToolCard(QFrame):
    clicked = Signal(str)

    def __init__(self, tool: Tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.setObjectName("toolCard")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(128)
        self.setMinimumWidth(200)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        icon = QLabel(tool.icon, self)
        icon.setObjectName("cardIcon")
        name = QLabel(tool.name, self)
        name.setObjectName("cardName")
        desc = QLabel(tool.description, self)
        desc.setObjectName("cardDesc")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        lay.addWidget(icon)
        lay.addWidget(name)
        lay.addWidget(desc, 1)
        self.setToolTip(tool_tooltip(tool))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.tool.id)
        super().mouseReleaseEvent(event)


class HomePage(QWidget):
    open_tool = Signal(str)
    open_help = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(PAGE_PAD, 22, PAGE_PAD, 16)
        lay.setSpacing(6)

        head = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t = QLabel("所有 PDF 工具", self)
        t.setObjectName("homeTitle")
        s = QLabel(f"{len(TOOLS)} 種工具・全部在本機處理，檔案不會上傳", self)
        s.setObjectName("pageDesc")
        title_box.addWidget(t)
        title_box.addWidget(s)
        head.addLayout(title_box)
        head.addStretch()
        self.search = QLineEdit(self)
        self.search.setObjectName("searchBox")
        self.search.setPlaceholderText("🔍  搜尋工具，例如：合併、Word、密碼")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(300)
        self.search.textChanged.connect(self._relayout)
        head.addWidget(self.search, 0, Qt.AlignBottom)
        lay.addLayout(head)
        lay.addSpacing(8)
        self.welcome = self._build_welcome()
        lay.addWidget(self.welcome)

        self.sections = []  # (標題 QLabel, grid, [cards])
        for cat_id, cat_name in CATEGORIES:
            lbl = QLabel(cat_name, self)
            lbl.setObjectName("catLabel")
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(12)
            cards = []
            for tool in (t for t in TOOLS if t.category == cat_id):
                card = ToolCard(tool, self)
                card.clicked.connect(self.open_tool)
                cards.append(card)
            lay.addWidget(lbl)
            lay.addLayout(grid)
            lay.addSpacing(10)
            self.sections.append((lbl, grid, cards))
        self.empty = QLabel("找不到符合的工具", self)
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty)
        lay.addStretch()
        self._cols = 0
        self._relayout()

    def _build_welcome(self) -> QFrame:
        """首頁上方的新手提示；按「不再顯示」後記錄在使用者設定中"""
        box = QFrame(self)
        box.setObjectName("welcome")
        row = QHBoxLayout(box)
        row.setContentsMargins(16, 10, 10, 10)
        row.setSpacing(12)
        icon = QLabel("👋", box)
        icon.setStyleSheet("font-size: 22px; background: transparent;")
        texts = QVBoxLayout()
        texts.setSpacing(0)
        t = QLabel("第一次使用嗎？", box)
        t.setObjectName("welcomeTitle")
        d = QLabel("三步驟即可完成：選擇工具 → 拖入檔案 → 按下藍色按鈕。各工具頁右上角也有「❓ 使用說明」。", box)
        d.setObjectName("welcomeText")
        d.setWordWrap(True)
        texts.addWidget(t)
        texts.addWidget(d)
        b_help = QPushButton("📖 查看使用教學", box)
        b_help.setObjectName("primaryBtnSm")
        b_help.clicked.connect(self.open_help)
        b_hide = QPushButton("不再顯示", box)
        b_hide.setObjectName("linkBtn")
        b_hide.clicked.connect(self.hide_welcome)
        row.addWidget(icon)
        row.addLayout(texts, 1)
        row.addWidget(b_help)
        row.addWidget(b_hide)
        box.setVisible(not app_settings().value("hide_welcome", False, type=bool))
        return box

    def hide_welcome(self):
        app_settings().setValue("hide_welcome", True)
        self.welcome.setVisible(False)
        self._relayout()

    def _columns(self) -> int:
        return max(1, min(5, (self.width() - 2 * PAGE_PAD + 12) // 232))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._columns() != self._cols:
            self._relayout()

    def _relayout(self, *_):
        cols = self._cols = self._columns()
        q = self.search.text().strip().lower()
        any_visible = False
        for lbl, grid, cards in self.sections:
            for c in cards:
                grid.removeWidget(c)
            visible = [c for c in cards if not q or q in (c.tool.name + c.tool.description + " ".join(c.tool.exts)).lower()]
            for c in cards:
                c.setVisible(c in visible)
            for i, c in enumerate(visible):
                grid.addWidget(c, i // cols, i % cols)
            for col in range(5):
                grid.setColumnStretch(col, 1 if col < cols else 0)
            lbl.setVisible(bool(visible))
            any_visible |= bool(visible)
        self.empty.setVisible(not any_visible)
        # 欄數 / 篩選改變後列數不同，需更新最小高度，捲動區域才不會把卡片擠壓重疊
        self.layout().activate()
        self.setMinimumHeight(self.layout().totalMinimumSize().height())


# ============================================================================
#  主視窗
# ============================================================================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} ({APP_NAME_EN})")
        self.resize(1180, 820)
        self.setMinimumSize(900, 640)
        self.worker: Optional[ToolWorker] = None
        self.pages: Dict[str, int] = {}          # tool id / HOME → stack index
        self.tool_pages: Dict[str, QWidget] = {}   # ToolPage 或 OrganizePage
        self.nav_rows: Dict[str, int] = {}

        self.setup_ui()
        self.apply_styles()

    # ---------------------------------------------------------------- 版面
    def setup_ui(self):
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)
        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # 左側導覽
        sidebar = QFrame(root)
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(12, 18, 12, 12)
        side_lay.setSpacing(4)
        lbl_app = QLabel(APP_NAME, sidebar)
        lbl_app.setObjectName("appTitle")
        lbl_sub = QLabel(APP_TAGLINE, sidebar)
        lbl_sub.setObjectName("appSubtitle")
        side_lay.addWidget(lbl_app)
        side_lay.addWidget(lbl_sub)
        side_lay.addSpacing(10)

        self.nav = QListWidget(sidebar)
        self.nav.setObjectName("nav")
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_lay.addWidget(self.nav, 1)

        btn_help = QPushButton("📖  使用教學", sidebar)
        btn_help.setObjectName("ghostBtn")
        btn_help.clicked.connect(lambda: show_help(self))
        side_lay.addWidget(btn_help)
        btn_about = QPushButton("ℹ️  關於", sidebar)
        btn_about.setObjectName("ghostBtn")
        btn_about.clicked.connect(self.show_about)
        side_lay.addWidget(btn_about)
        root_lay.addWidget(sidebar)

        # 頁面
        self.stack = QStackedWidget(root)
        self.stack.setObjectName("stack")
        self.home = HomePage()
        self.home.open_tool.connect(self.open_tool)
        self.home.open_help.connect(lambda: show_help(self))
        self._add_page(HOME, self.home)
        self._add_nav_item("🏠   所有工具", HOME)
        for cat_id, cat_name in CATEGORIES:
            self._add_nav_header(cat_name)
            for tool in (t for t in TOOLS if t.category == cat_id):
                page_cls = {"organize": OrganizePage, "sign": SignPage, "compare": ComparePage}.get(tool.page, ToolPage)
                page = page_cls(tool, self.append_log)
                page.run_requested.connect(self.run_tool)
                self.tool_pages[tool.id] = page
                self._add_page(tool.id, page)
                self._add_nav_item(f"{tool.icon}   {tool.name}", tool.id, tool_tooltip(tool))
        self.nav.currentItemChanged.connect(self._on_nav)
        self.nav.setCurrentRow(self.nav_rows[HOME])

        splitter = QSplitter(Qt.Vertical, root)
        splitter.setObjectName("mainSplit")
        splitter.addWidget(self.stack)
        splitter.addWidget(self._build_log_panel(root))
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([640, 160])
        root_lay.addWidget(splitter, 1)

    def _add_page(self, key: str, widget: QWidget):
        scroll = QScrollArea(self.stack)
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(widget)
        self.pages[key] = self.stack.addWidget(scroll)

    def _add_nav_item(self, text: str, key: str, tooltip: str = ""):
        item = QListWidgetItem(text)
        if tooltip:
            item.setToolTip(tooltip)
        item.setData(Qt.UserRole, key)
        item.setSizeHint(QSize(0, 34))
        self.nav.addItem(item)
        self.nav_rows[key] = self.nav.count() - 1

    def _add_nav_header(self, text: str):
        item = QListWidgetItem(text.upper())
        item.setFlags(Qt.NoItemFlags)
        item.setSizeHint(QSize(0, 30))
        f = QFont()
        f.setPointSizeF(8.5)
        f.setBold(True)
        item.setFont(f)
        item.setForeground(QColor("#94a3b8"))
        self.nav.addItem(item)

    def _on_nav(self, current: QListWidgetItem, _prev=None):
        if current is not None and current.data(Qt.UserRole):
            self.stack.setCurrentIndex(self.pages[current.data(Qt.UserRole)])

    def open_tool(self, tool_id: str):
        self.nav.setCurrentRow(self.nav_rows[tool_id])

    def _build_log_panel(self, parent) -> QFrame:
        panel = QFrame(parent)
        panel.setObjectName("logPanel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(PAGE_PAD, 10, PAGE_PAD, 14)
        lay.setSpacing(6)
        row = QHBoxLayout()
        lbl = QLabel("處理狀態", panel)
        lbl.setObjectName("sectionLabel")
        self.lbl_status = QLabel("待命中", panel)
        self.lbl_status.setObjectName("statusIdle")
        self.btn_cancel = QPushButton("取消", panel)
        self.btn_cancel.setObjectName("dangerBtn")
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self.cancel_task)
        btn_clear = QPushButton("清除日誌", panel)
        btn_clear.setObjectName("linkBtn")
        btn_clear.clicked.connect(lambda: self.log_view.clear())
        row.addWidget(lbl)
        row.addWidget(self.lbl_status)
        row.addWidget(self.btn_cancel)
        row.addStretch()
        self.output_dir = OutputDirSelector(panel)
        self.output_dir.changed.connect(self._output_dir_changed)
        row.addWidget(self.output_dir)
        self.ask_name = QCheckBox("詢問檔名", panel)
        self.ask_name.setToolTip("只處理 1 個檔案、產出 1 個檔案時，完成後跳出「另存新檔」視窗，可修改檔名與位置；"
                                 "批次處理多個檔案時一律自動命名。")
        self.ask_name.setChecked(app_settings().value("output/ask_name", True, type=bool))
        self.ask_name.toggled.connect(lambda on: app_settings().setValue("output/ask_name", on))
        row.addSpacing(8)
        row.addWidget(self.ask_name)
        row.addSpacing(8)
        row.addWidget(btn_clear)
        lay.addLayout(row)
        self.progress_bar = QProgressBar(panel)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        lay.addWidget(self.progress_bar)
        self.log_view = QPlainTextEdit(panel)
        self.log_view.setReadOnly(True)
        self.log_view.setObjectName("logView")
        self.log_view.setMinimumHeight(60)
        self.log_view.setPlaceholderText("處理紀錄與即時進度將顯示於此...")
        lay.addWidget(self.log_view)
        return panel

    # ---------------------------------------------------------------- 狀態 / 日誌
    def append_log(self, text: str):
        self.log_view.appendPlainText(text)
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _set_status(self, text: str, state: str):
        self.lbl_status.setText(text)
        self.lbl_status.setObjectName({"busy": "statusBusy", "ok": "statusOk",
                                       "warn": "statusWarn", "err": "statusErr"}.get(state, "statusIdle"))
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)

    def set_busy(self, busy: bool):
        for page in self.tool_pages.values():
            page.run_btn.setEnabled(not busy)
        self.btn_cancel.setVisible(busy)
        self.btn_cancel.setEnabled(True)
        if busy:
            QApplication.setOverrideCursor(Qt.BusyCursor)
        else:
            QApplication.restoreOverrideCursor()

    # ---------------------------------------------------------------- 執行
    def run_tool(self, tool_id: str):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "請稍候", "目前仍有任務在處理中，請等待完成或按「取消」。")
            return
        page = self.tool_pages[tool_id]
        tool = page.tool
        problem = page.validate()
        if problem:
            QMessageBox.warning(self, tool.name, problem)
            return
        files = page.input_files()
        out_dir = self.output_dir.out_dir()
        if out_dir and not os.path.isdir(out_dir):
            QMessageBox.warning(self, tool.name, f"輸出資料夾不存在：\n{out_dir}\n\n請在下方「輸出位置」重新選擇。")
            return

        target = None
        if tool.combine:
            start = page.default_output_path()
            if out_dir:                       # 存檔對話框預設開在指定的輸出資料夾
                start = os.path.join(out_dir, os.path.basename(start))
            ext = os.path.splitext(tool.default_output)[1]
            target, _ = QFileDialog.getSaveFileName(self, f"儲存 {tool.name} 結果", start, f"*{ext}")
            if not target:
                return
            # 不可存成正在處理的檔案 (整理頁面例外：它設計為可安全地存回原檔)
            if tool.id != "organize" and any(same_file(target, f) for f in files):
                QMessageBox.warning(self, tool.name, "不能存成正在處理的檔案，以免原檔被覆蓋。\n請換一個檔名。")
                return

        self.progress_bar.setValue(0)
        self.append_log("─" * 48)
        self.append_log(f"▶ {tool.name}：{page.summary()}")
        self._set_status("處理中…", "busy")

        worker = ToolWorker(tool, files, page.option_values(), target=target, out_dir=out_dir)
        worker.progress.connect(self.on_progress)
        worker.done.connect(self.on_done)
        self._running_page = page
        self._running_files = list(files)
        worker.finished.connect(self.on_thread_done)  # 執行緒真正結束才解除鎖定
        self.worker = worker
        self.set_busy(True)
        worker.start()

    def cancel_task(self):
        if self.worker is not None:
            self.worker.cancel()
            self.btn_cancel.setEnabled(False)
            self._set_status("取消中…", "busy")
            self.append_log("⏹ 已要求取消，將在目前步驟結束後停止")

    def _output_dir_changed(self):
        d = self.output_dir.out_dir()
        self.append_log(f"📁 輸出位置：{d}" if d else "📁 輸出位置：與原始檔案相同的資料夾")

    def on_thread_done(self):
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        self.set_busy(False)

    def on_progress(self, info: dict):
        if "percent" in info:
            self.progress_bar.setValue(info["percent"])
        if info.get("message"):
            self.append_log(info["message"])

    def ask_save_name(self, result: dict) -> None:
        """單一檔案、單一輸出時：讓使用者在「另存新檔」視窗修改檔名與位置 (預設為自動命名的結果)。"""
        page = getattr(self, "_running_page", None)
        outs = result["outputs"]
        if (page is None or page.tool.combine or result["cancelled"] or result["failures"]
                or len(getattr(self, "_running_files", [])) != 1 or len(outs) != 1
                or not os.path.isfile(outs[0]) or not self.ask_name.isChecked()):
            return
        produced = outs[0]
        ext = os.path.splitext(produced)[1]
        kind = f"{ext[1:].upper()} 檔案 (*{ext})" if ext else "所有檔案 (*)"
        target, _ = QFileDialog.getSaveFileName(self, f"儲存 {page.tool.name} 結果", produced, kind)
        if not target:
            self.append_log("  ℹ 已使用自動命名的檔名")
            return
        if ext and not os.path.splitext(target)[1]:
            target += ext
        if same_file(target, produced):
            return
        try:
            replace_file(produced, target)      # 存檔視窗已確認過要取代；中途失敗也不會遺失任何一方
        except OSError as e:
            QMessageBox.warning(self, page.tool.name,
                                f"無法儲存到：\n{target}\n\n{e}\n\n檔案仍保留在：\n{produced}")
            return
        result["outputs"] = [target]

    def on_done(self, result: dict):
        self.ask_save_name(result)
        outputs, failures, cancelled = result["outputs"], result["failures"], result["cancelled"]
        self.progress_bar.setValue(100 if not cancelled else self.progress_bar.value())
        for path in outputs[:8]:
            self.append_log(f"  ✔ {path}")
        if len(outputs) > 8:
            self.append_log(f"  … 以及其他 {len(outputs) - 8} 個檔案")
        for path, msg in failures:
            self.append_log(f"  ✖ {msg}")

        if cancelled:
            self._set_status("已取消", "warn")
            summary = f"已取消。取消前完成 {len(outputs)} 個輸出。"
        elif failures and outputs:
            self._set_status(f"部分完成・{len(failures)} 個失敗", "warn")
            summary = f"完成 {len(outputs)} 個輸出，{len(failures)} 個檔案失敗："
        elif failures:
            self._set_status("失敗", "err")
            summary = "處理失敗："
        else:
            self._set_status(f"完成・產出 {len(outputs)} 個檔案", "ok")
            summary = f"完成！共產出 {len(outputs)} 個檔案。"
        self.append_log(("✔ " if not failures and not cancelled else "⚠ ") + summary.rstrip("："))
        after_run = getattr(getattr(self, "_running_page", None), "after_run", None)
        if after_run:
            after_run(result)
            if failures and outputs and not cancelled and not self._running_page.tool.combine:
                self.append_log("  ℹ 已成功的檔案已從清單移除，清單中保留失敗的檔案，可修正後重試")
        self.show_result_dialog(summary, outputs, failures)

    def show_result_dialog(self, summary: str, outputs: List[str], failures: list):
        box = QMessageBox(self)
        box.setWindowTitle("處理結果")
        box.setIcon(QMessageBox.Warning if failures else QMessageBox.Information)
        details = "\n".join(f"• {msg}" for _, msg in failures[:6])
        if len(failures) > 6:
            details += f"\n… 以及其他 {len(failures) - 6} 個"
        box.setText(summary + ("\n\n" + details if details else ""))
        open_btn = box.addButton("開啟資料夾", QMessageBox.AcceptRole) if outputs else None
        box.addButton("關閉", QMessageBox.RejectRole)
        box.exec()
        if open_btn is not None and box.clickedButton() is open_btn:
            self.open_folder(outputs[0])

    @staticmethod
    def open_folder(path: str):
        target = path if os.path.isdir(path) else os.path.dirname(path)
        try:
            os.startfile(target)
        except Exception:
            pass

    # ---------------------------------------------------------------- 其他
    def show_about(self):
        AboutDialog(self).exec()

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        for page in self.tool_pages.values():
            if hasattr(page, "shutdown"):
                page.shutdown()
        super().closeEvent(event)

    def apply_styles(self):
        # 套用到整個應用程式 (而非只有主視窗)，獨立的對話框也會是一致的淺色外觀
        app = QApplication.instance()
        app.setPalette(light_palette())
        app.setStyleSheet(build_stylesheet())


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)        # 決定簽名庫等使用者資料的存放位置 (%APPDATA%/PDFWorkstation)
    app.setStyle("Fusion")  # 跨 Windows 版本一致的繪製基礎，QSS 效果才可預期
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
