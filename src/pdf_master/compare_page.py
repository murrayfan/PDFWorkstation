"""比較 PDF 頁面：選擇兩個版本 → 背景比對 → 左右並排標示差異，點選變更清單即跳到該處。"""
import os
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from . import compare as C
from .errors import friendly_error
from .pdf_tools import PDFMasterTools as T, _open_pdf
from .registry import Tool
from .sign import ZoomView
from .widgets import DropZone, make_page_header

VIEW_PX = 1400            # 頁面預覽算圖的最長邊像素


class CompareWorker(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)
    progress = Signal(int)

    def __init__(self, a: str, b: str, mode: str, parent=None):
        super().__init__(parent)
        self.a, self.b, self.mode = a, b, mode

    def run(self):
        try:
            cb = lambda info: self.progress.emit(int(info["current"] / info["total"] * 100))
            self.finished_ok.emit(C.compare_pdfs(self.a, self.b, self.mode, cb))
        except Exception as e:
            self.failed.emit(friendly_error(e, self.a))


class FileSlot(QFrame):
    """單一檔案選擇區：拖放或按鈕選檔，顯示檔名"""
    changed = Signal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.path: Optional[str] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        head = QHBoxLayout()
        lbl = QLabel(title, self)
        lbl.setObjectName("sectionLabel")
        self.name = QLabel("尚未選擇", self)
        self.name.setObjectName("countLabel")
        b = QPushButton("選擇…", self)
        b.clicked.connect(self.browse)
        head.addWidget(lbl)
        head.addWidget(self.name, 1)
        head.addWidget(b)
        lay.addLayout(head)
        self.drop = DropZone([".pdf"], "拖曳 PDF 至此處", self)
        self.drop.setMinimumHeight(60)
        self.drop.files_dropped.connect(lambda files: self.set_path(files[0]))
        lay.addWidget(self.drop)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "選擇 PDF", "", "PDF 檔案 (*.pdf)")
        if path:
            self.set_path(path)

    def set_path(self, path: Optional[str]):
        self.path = os.path.normpath(os.path.abspath(path)) if path else None
        self.name.setText(os.path.basename(self.path) if self.path else "尚未選擇")
        self.name.setToolTip(self.path or "")
        self.changed.emit()


class DocPane(QWidget):
    """單側文件預覽：一次顯示一頁，疊上差異標示框"""
    page_changed = Signal(int)

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.path: Optional[str] = None
        self.sizes: List[tuple] = []
        self.marks: Dict[int, List[tuple]] = {}      # 頁 → [(rect, type, change_index)]
        self.current = -1
        self.focus_index = -1
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        head = QHBoxLayout()
        self.title = QLabel(title, self)
        self.title.setObjectName("sectionLabel")
        self.b_prev = QPushButton("◀", self)
        self.b_next = QPushButton("▶", self)
        for b in (self.b_prev, self.b_next):
            b.setFixedWidth(36)
        self.lbl_page = QLabel("", self)
        self.lbl_page.setObjectName("countLabel")
        self.b_prev.clicked.connect(lambda: self.step(-1))
        self.b_next.clicked.connect(lambda: self.step(1))
        head.addWidget(self.title, 1)
        head.addWidget(self.b_prev)
        head.addWidget(self.lbl_page)
        head.addWidget(self.b_next)
        lay.addLayout(head)
        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor("#e2e8f0"))
        self.view = ZoomView(self.scene, self)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setMinimumHeight(420)
        lay.addWidget(self.view, 1)

    def load(self, path: str, sizes: List[tuple], marks: Dict[int, List[tuple]]):
        self.path, self.sizes, self.marks = path, sizes, marks
        self.current = -1
        self.show_page(0)

    def step(self, d: int):
        self.show_page(self.current + d, emit=True)

    def show_page(self, pno: int, emit: bool = False, focus: int = -1):
        if not self.path or not self.sizes:
            return
        pno = max(0, min(pno, len(self.sizes) - 1))
        if pno != self.current or focus != self.focus_index:
            self.current, self.focus_index = pno, focus
            self._render()
        self.lbl_page.setText(f"{pno + 1} / {len(self.sizes)}")
        self.b_prev.setEnabled(pno > 0)
        self.b_next.setEnabled(pno < len(self.sizes) - 1)
        if emit:
            self.page_changed.emit(pno)

    def _render(self):
        self.scene.clear()
        w, h = self.sizes[self.current]
        try:
            doc = _open_pdf(self.path)
            try:
                tw, th, stride, data = T.render_thumbnail(doc, self.current, VIEW_PX)
            finally:
                doc.close()
            img = QImage(data, tw, th, stride, QImage.Format_RGB888).copy()
            bg = QGraphicsPixmapItem(QPixmap.fromImage(img))
            bg.setTransformationMode(Qt.SmoothTransformation)
            bg.setScale(w / tw)
            self.scene.addItem(bg)
        except Exception as e:
            self.scene.addText(friendly_error(e, self.path))
        focus_rect = None
        for rect, kind, idx in self.marks.get(self.current, []):
            r, g, b = (int(v * 255) for v in C.COLORS[kind])
            item = QGraphicsRectItem(QRectF(rect[0] - 1, rect[1] - 1, rect[2] - rect[0] + 2, rect[3] - rect[1] + 2))
            focused = idx == self.focus_index
            item.setBrush(QBrush(QColor(r, g, b, 110 if focused else 70)))
            item.setPen(QPen(QColor(r, g, b), 2.2 if focused else 0.8))
            item.setToolTip(C.LABELS[kind])
            self.scene.addItem(item)
            if focused:
                focus_rect = item.rect() if focus_rect is None else focus_rect.united(item.rect())
        self.scene.setSceneRect(QRectF(0, 0, w, h))
        self.fit()
        if focus_rect is not None:
            self.view.centerOn(focus_rect.center())

    def fit(self):
        if self.current >= 0 and not self.view.zoomed:
            self.view.fitInView(self.scene.sceneRect().adjusted(-6, -6, 6, 6), Qt.KeepAspectRatio)

    def clear(self):
        self.path, self.sizes, self.marks, self.current = None, [], {}, -1
        self.scene.clear()
        self.lbl_page.setText("")


class ComparePage(QWidget):
    run_requested = Signal(str)

    def __init__(self, tool: Tool, log, parent=None):
        super().__init__(parent)
        self.tool = tool
        self._log = log
        self.setObjectName("page")
        self.result: Optional[Dict[str, Any]] = None
        self.worker: Optional[CompareWorker] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 12)
        lay.setSpacing(10)
        lay.addLayout(make_page_header(self, tool.icon, tool.name, tool.description, help_id=tool.id))

        files = QHBoxLayout()
        files.setSpacing(10)
        self.slot_a = FileSlot("原始版本 (A)", self)
        self.slot_b = FileSlot("修改版本 (B)", self)
        b_swap = QPushButton("⇄", self)
        b_swap.setToolTip("對調 A / B")
        b_swap.setFixedWidth(40)
        b_swap.clicked.connect(self.swap)
        files.addWidget(self.slot_a, 1)
        files.addWidget(b_swap, 0, Qt.AlignVCenter)
        files.addWidget(self.slot_b, 1)
        lay.addLayout(files)
        for slot in (self.slot_a, self.slot_b):
            slot.changed.connect(self._files_changed)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("比較方式：", self))
        self.mode = QComboBox(self)
        self.mode.addItem("文字內容（找出新增、刪除、修改的文字）", "text")
        self.mode.addItem("視覺外觀（掃描檔、圖面、版面差異）", "visual")
        bar.addWidget(self.mode)
        self.b_compare = QPushButton("🔍 開始比較", self)
        self.b_compare.setObjectName("primaryBtnSm")
        self.b_compare.clicked.connect(self.start_compare)
        bar.addWidget(self.b_compare)
        self.chk_sync = QCheckBox("同步翻頁", self)
        self.chk_sync.setChecked(True)
        bar.addWidget(self.chk_sync)
        bar.addStretch()
        self.lbl_summary = QLabel("", self)
        self.lbl_summary.setObjectName("countLabel")
        bar.addWidget(self.lbl_summary)
        lay.addLayout(bar)

        body = QHBoxLayout()
        body.setSpacing(10)
        self.pane_a = DocPane("A 原始", self)
        self.pane_b = DocPane("B 修改", self)
        self.pane_a.page_changed.connect(lambda p: self._sync(self.pane_b, p))
        self.pane_b.page_changed.connect(lambda p: self._sync(self.pane_a, p))
        body.addWidget(self.pane_a, 1)
        body.addWidget(self.pane_b, 1)
        side = QVBoxLayout()
        lbl = QLabel("變更清單", self)
        lbl.setObjectName("sectionLabel")
        side.addWidget(lbl)
        self.change_list = QListWidget(self)
        self.change_list.setObjectName("fileList")
        self.change_list.setFixedWidth(260)
        self.change_list.setWordWrap(True)
        self.change_list.currentRowChanged.connect(self.goto_change)
        side.addWidget(self.change_list, 1)
        legend = QLabel(" ".join(
            f'<span style="background:rgba({",".join(str(int(v * 255)) for v in C.COLORS[k])},0.45);">'
            f'&nbsp;{C.LABELS[k]}&nbsp;</span>' for k in ("removed", "added", "changed", "visual")), self)
        legend.setTextFormat(Qt.RichText)
        side.addWidget(legend)
        body.addLayout(side)
        lay.addLayout(body, 1)

        tip = QLabel("💡 點選變更清單可同時跳到兩邊的對應位置；Ctrl + 滾輪放大。"
                     "下方按鈕可匯出左右並排、標示差異的比較報告 PDF。", self)
        tip.setObjectName("tip")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.run_btn = QPushButton(tool.action, self)
        self.run_btn.setObjectName("primaryBtn")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(lambda: self.run_requested.emit(tool.id))
        lay.addWidget(self.run_btn)
        self._files_changed()

    # ---------------------------------------------------------------- MainWindow 介面
    def validate(self) -> Optional[str]:
        if not (self.slot_a.path and self.slot_b.path):
            return "請選擇要比較的兩個 PDF（原始版本 A 與修改版本 B）。"
        return None

    def option_values(self) -> dict:
        return {"mode": self.mode.currentData()}

    def input_files(self) -> List[str]:
        return [p for p in (self.slot_a.path, self.slot_b.path) if p]

    def default_output_path(self) -> str:
        a, b = self.slot_a.path, self.slot_b.path
        stem = lambda p: os.path.splitext(os.path.basename(p))[0]
        return os.path.join(os.path.dirname(a), f"比較報告_{stem(a)}_vs_{stem(b)}.pdf")

    def summary(self) -> str:
        return f"{os.path.basename(self.slot_a.path)} ↔ {os.path.basename(self.slot_b.path)}"

    def shutdown(self):
        if self.worker is not None:
            self.worker.wait(10000)

    # ---------------------------------------------------------------- 動作
    def swap(self):
        a, b = self.slot_a.path, self.slot_b.path
        self.slot_a.set_path(b)
        self.slot_b.set_path(a)

    def _files_changed(self):
        self.result = None
        self.change_list.clear()
        self.lbl_summary.setText("")
        self.pane_a.clear()
        self.pane_b.clear()
        self.b_compare.setEnabled(bool(self.slot_a.path and self.slot_b.path) and self.worker is None)

    def start_compare(self):
        problem = self.validate()
        if problem:
            self._log("⚠ " + problem)
            return
        if self.worker is not None:
            return
        self.b_compare.setEnabled(False)
        self.lbl_summary.setText("比較中…")
        self.worker = CompareWorker(self.slot_a.path, self.slot_b.path, self.mode.currentData(), self)
        self.worker.progress.connect(lambda p: self.lbl_summary.setText(f"比較中… {p}%"))
        self.worker.finished_ok.connect(self.show_result)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._worker_done)
        self.worker.start()

    def _worker_done(self):
        self.worker.deleteLater()
        self.worker = None
        self.b_compare.setEnabled(bool(self.slot_a.path and self.slot_b.path))

    def _on_failed(self, msg: str):
        self.lbl_summary.setText("比較失敗")
        self._log(f"✖ {msg}")

    def show_result(self, result: Dict[str, Any]):
        self.result = result
        marks_a: Dict[int, List[tuple]] = {}
        marks_b: Dict[int, List[tuple]] = {}
        self.change_list.blockSignals(True)
        self.change_list.clear()
        for i, c in enumerate(result["changes"]):
            for p, r in c["a"]:
                marks_a.setdefault(p, []).append((r, c["type"], i))
            for p, r in c["b"]:
                marks_b.setdefault(p, []).append((r, c["type"], i))
            r, g, b = (int(v * 255) for v in C.COLORS[c["type"]])
            item = QListWidgetItem(f"{C.LABELS[c['type']]}・A{c['a_page'] + 1}/B{c['b_page'] + 1}\n{C.change_title(c, 80)}")
            item.setBackground(QColor(r, g, b, 40))
            self.change_list.addItem(item)
        self.change_list.blockSignals(False)
        self.pane_a.load(self.slot_a.path, result["a_pages"], marks_a)
        self.pane_b.load(self.slot_b.path, result["b_pages"], marks_b)
        text = C.summary_text(result["stats"])
        self.lbl_summary.setText(f"結果：{text}")
        self._log(f"比較完成：{text}")

    def goto_change(self, row: int):
        if self.result is None or row < 0:
            return
        c = self.result["changes"][row]
        pa = c["a"][0][0] if c["a"] else c["a_page"]
        pb = c["b"][0][0] if c["b"] else c["b_page"]
        self.pane_a.show_page(pa, focus=row)
        self.pane_b.show_page(pb, focus=row)

    def _sync(self, other: DocPane, pno: int):
        if self.chk_sync.isChecked() and other.sizes:
            other.show_page(pno, focus=other.focus_index)
