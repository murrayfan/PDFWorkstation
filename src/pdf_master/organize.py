"""整理頁面：以縮圖拖曳排序、旋轉、刪除、插入空白頁，可同時整理多個 PDF，支援復原。"""
import os
import threading
from typing import Dict, List, Optional, Tuple

import math

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QColor, QCursor, QFont, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QShortcut,
    QTransform,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QLabel, QListView, QListWidget,
    QListWidgetItem, QMenu, QPushButton, QScrollArea, QStyle, QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget,
)

from .errors import friendly_error
from .pdf_tools import PDFMasterTools as T, _open_pdf
from .registry import Tool
from .widgets import DropZone, make_page_header

ROLE = Qt.UserRole
THUMB_PX = 180            # 縮圖算圖尺寸 (最長邊)
CELL = QSize(150, 206)    # 每格大小
BOX = QRect(15, 10, 120, 150)   # 縮圖顯示區 (相對於格子)
UNDO_LIMIT = 50
BTN = 26                  # 縮圖上快捷鈕直徑
# (提示文字, 滑鼠移上時的底色)
PAGE_BUTTONS = (("放大預覽", "#059669"), ("向右旋轉 90°", "#2563eb"), ("刪除此頁", "#dc2626"))
SOURCE_COLORS = ["#2563eb", "#db2777", "#059669", "#d97706", "#7c3aed", "#0891b2", "#dc2626", "#4d7c0f"]

Key = Tuple[str, int]


# ============================================================================
#  背景算縮圖
# ============================================================================

class ThumbLoader(QThread):
    """佇列式縮圖算圖執行緒；QImage 可在非 GUI 執行緒建立，QPixmap 則在 GUI 端轉換。"""
    loaded = Signal(str, int, QImage)
    failed = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._queue: List[Tuple[str, List[int]]] = []
        self._lock = threading.Lock()
        self._stop = False
        self.finished.connect(self._restart_if_needed)

    def enqueue(self, src: str, pages: List[int]):
        with self._lock:
            self._queue.append((src, pages))
        self._stop = False
        if not self.isRunning():
            self.start()

    def clear(self):
        with self._lock:
            self._queue.clear()

    def stop(self):
        self._stop = True
        self.clear()
        self.wait(3000)

    def _restart_if_needed(self):
        # run() 判定佇列為空、但尚未結束的瞬間有新工作加入時，結束後補啟動
        with self._lock:
            pending = bool(self._queue)
        if pending and not self._stop:
            self.start()

    def run(self):
        while not self._stop:
            with self._lock:
                if not self._queue:
                    return
                src, pages = self._queue.pop(0)
            try:
                doc = _open_pdf(src)
            except Exception as e:
                self.failed.emit(src, friendly_error(e, src))
                continue
            try:
                for pno in pages:
                    if self._stop:
                        break
                    w, h, stride, data = T.render_thumbnail(doc, pno, THUMB_PX)
                    img = QImage(data, w, h, stride, QImage.Format_RGB888).copy()
                    self.loaded.emit(src, pno, img)
            except Exception as e:
                self.failed.emit(src, friendly_error(e, src))
            finally:
                doc.close()


# ============================================================================
#  縮圖格子的繪製 (含滑鼠移入時的旋轉 / 刪除快捷鈕)
# ============================================================================

class PageDelegate(QStyledItemDelegate):
    preview_clicked = Signal(int)
    rotate_clicked = Signal(int)
    delete_clicked = Signal(int)

    def __init__(self, page: "OrganizePage"):
        super().__init__(page)
        self.page = page
        self._rotated: Dict[Tuple[str, int, int], QPixmap] = {}

    def sizeHint(self, option, index) -> QSize:
        return CELL

    @staticmethod
    def _buttons(cell: QRect) -> Tuple[QRect, ...]:
        """預覽、旋轉、刪除 三顆鈕，由右往左排在縮圖右上角"""
        top = cell.top() + BOX.top() + 6
        right = cell.left() + BOX.right() - 6
        return tuple(QRect(right - BTN - i * (BTN + 6), top, BTN, BTN) for i in (2, 1, 0))

    @staticmethod
    def _draw_zoom_icon(p: QPainter, r: QRect, color: QColor):
        """放大鏡：圓 + 右下把手 + 中間加號"""
        c = QPointF(r.center()) + QPointF(-1.0, -1.0)
        rad = r.width() * 0.2
        pen = QPen(color, 1.9)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, rad, rad)
        k = rad * 0.7071
        p.drawLine(c + QPointF(k, k), c + QPointF(rad * 1.75, rad * 1.75))
        pen.setWidthF(1.5)
        p.setPen(pen)
        m = rad * 0.5
        p.drawLine(c + QPointF(-m, 0), c + QPointF(m, 0))
        p.drawLine(c + QPointF(0, -m), c + QPointF(0, m))

    @staticmethod
    def _draw_rotate_icon(p: QPainter, r: QRect, color: QColor):
        """順時針旋轉圖示：開口在上方的圓弧 + 箭頭"""
        c = QPointF(r.center()) + QPointF(0.5, 0.5)
        rad = r.width() * 0.24
        start, span = 100.0, -290.0
        pen = QPen(color, 1.9)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(c.x() - rad, c.y() - rad, 2 * rad, 2 * rad), int(start * 16), int(span * 16))
        end = math.radians(start + span)
        tip_base = QPointF(c.x() + rad * math.cos(end), c.y() - rad * math.sin(end))
        d = QPointF(math.sin(end), math.cos(end))            # 順時針切線方向
        n = QPointF(math.cos(end), -math.sin(end))           # 徑向
        a = 3.4
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([tip_base + d * a, tip_base - d * (a * 0.35) + n * a,
                                 tip_base - d * (a * 0.35) - n * a]))

    @staticmethod
    def _draw_close_icon(p: QPainter, r: QRect, color: QColor):
        k = r.width() * 0.17
        c = QPointF(r.center()) + QPointF(0.5, 0.5)
        pen = QPen(color, 1.9)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(c + QPointF(-k, -k))
        path.lineTo(c + QPointF(k, k))
        path.moveTo(c + QPointF(k, -k))
        path.lineTo(c + QPointF(-k, k))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def _paint_buttons(self, p: QPainter, cell: QRect, view):
        mouse = view.viewport().mapFromGlobal(QCursor.pos()) if view is not None else None
        draw = (self._draw_zoom_icon, self._draw_rotate_icon, self._draw_close_icon)
        for rect, (_tip, accent), icon in zip(self._buttons(cell), PAGE_BUTTONS, draw):
            hot = mouse is not None and rect.contains(mouse)
            rf = QRectF(rect)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15, 23, 42, 40))                       # 陰影
            p.drawEllipse(rf.translated(0, 1.5))
            p.setBrush(QColor(accent) if hot else QColor("#ffffff"))
            p.setPen(QPen(QColor(accent) if hot else QColor("#e2e8f0"), 1))
            p.drawEllipse(rf.adjusted(0.5, 0.5, -0.5, -0.5))
            icon(p, rect, QColor("#ffffff") if hot else QColor(accent))

    def _pixmap(self, spec: dict) -> Optional[QPixmap]:
        img = self.page.thumbs.get((spec["src"], spec["page"]))
        if img is None:
            return None
        key = (spec["src"], spec["page"], spec["rotate"])
        pm = self._rotated.get(key)
        if pm is None:
            pm = QPixmap.fromImage(img.transformed(QTransform().rotate(spec["rotate"])) if spec["rotate"] else img)
            self._rotated[key] = pm
        return pm

    def forget(self):
        self._rotated.clear()

    def paint(self, p: QPainter, option, index):
        spec = index.data(ROLE)
        if not spec:
            return
        cell = option.rect
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        # 格子底色
        bg = cell.adjusted(3, 3, -3, -3)
        if selected or hover:
            p.setPen(QPen(QColor("#2563eb" if selected else "#93c5fd"), 2))
            p.setBrush(QColor("#dbeafe" if selected else "#ffffff"))
            p.drawRoundedRect(QRectF(bg), 10, 10)

        # 頁面縮圖 (依旋轉後的長寬比縮放置中)
        w, h = spec.get("_w", 595), spec.get("_h", 842)
        if spec["rotate"] in (90, 270):
            w, h = h, w
        box = BOX.translated(cell.topLeft())
        scale = min(box.width() / w, box.height() / h)
        tw, th = max(1, int(w * scale)), max(1, int(h * scale))
        target = QRect(box.center().x() - tw // 2, box.center().y() - th // 2, tw, th)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 23, 42, 28))
        p.drawRect(target.translated(2, 3))                      # 陰影
        p.setBrush(QColor("#ffffff"))
        p.drawRect(target)
        if spec.get("blank"):
            p.setPen(QColor("#94a3b8"))
            p.drawText(target, Qt.AlignCenter, "空白頁")
        else:
            pm = self._pixmap(spec)
            if pm is not None:
                p.drawPixmap(target, pm)
            else:
                p.setPen(QColor("#cbd5e1"))
                p.drawText(target, Qt.AlignCenter, "載入中…")
        p.setPen(QPen(QColor("#cbd5e1"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(target)

        # 來源標記 (多個檔案時以顏色 + 字母區分)
        if not spec.get("blank") and len(self.page.sources) > 1:
            idx = self.page.sources.index(spec["src"]) if spec["src"] in self.page.sources else 0
            badge = QRect(target.left() + 4, target.top() + 4, 18, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(SOURCE_COLORS[idx % len(SOURCE_COLORS)]))
            p.drawRoundedRect(QRectF(badge), 4, 4)
            p.setPen(QColor("#ffffff"))
            f = QFont(p.font())
            f.setPointSizeF(8)
            f.setBold(True)
            p.setFont(f)
            p.drawText(badge, Qt.AlignCenter, chr(65 + idx % 26))

        # 旋轉標記
        if spec["rotate"]:
            tag = QRect(target.left() + 4, target.bottom() - 21, 38, 17)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15, 23, 42, 170))
            p.drawRoundedRect(QRectF(tag), 8, 8)
            p.setPen(QColor("#ffffff"))
            f = QFont(p.font())
            f.setPointSizeF(7.5)
            p.setFont(f)
            p.drawText(tag, Qt.AlignCenter, f"↻{spec['rotate']}°")

        # 頁碼 (新順序) 與原始頁碼
        f = QFont(option.font)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#1e3a8a" if selected else "#0f172a"))
        num = QRect(cell.left(), cell.top() + BOX.bottom() + 6, cell.width(), 18)
        p.drawText(num, Qt.AlignCenter, str(index.row() + 1))
        f.setBold(False)
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
        p.setFont(f)
        p.setPen(QColor("#64748b"))
        sub = "新增" if spec.get("blank") else f"原第 {spec['page'] + 1} 頁"
        p.drawText(num.translated(0, 17), Qt.AlignCenter, sub)

        # 滑鼠移入：快捷鈕
        if hover:
            self._paint_buttons(p, cell, option.widget)
        p.restore()

    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.ToolTip:
            for rect, (tip, _accent) in zip(self._buttons(option.rect), PAGE_BUTTONS):
                if rect.contains(event.pos()):
                    QToolTip.showText(event.globalPos(), tip, view, rect)
                    return True
        return super().helpEvent(event, view, option, index)

    def editorEvent(self, event, model, option, index):
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            pos = event.position().toPoint()
            sigs = (self.preview_clicked, self.rotate_clicked, self.delete_clicked)
            for rect, sig in zip(self._buttons(option.rect), sigs):
                if rect.contains(pos):
                    if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                        sig.emit(index.row())
                    return True        # 吃掉事件：不改變選取、不啟動拖曳
        return super().editorEvent(event, model, option, index)


# ============================================================================
#  縮圖格線 (內部拖曳排序 + 外部拖入 PDF)
# ============================================================================

class PageGrid(QListWidget):
    files_dropped = Signal(list, int)   # 檔案, 插入位置
    delete_pressed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageGrid")
        # ListMode + LeftToRight + 換行 才能用 InternalMove 正確「重新排序」(IconMode 只會自由擺放)
        self.setViewMode(QListView.ListMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.Adjust)
        self.setUniformItemSizes(True)
        self.setSpacing(2)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.setMouseTracking(True)
        self.setMinimumHeight(340)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    def mouseMoveEvent(self, event):
        # 快捷鈕的滑鼠移入效果與手形游標 (格子內移動時 Qt 不會自動重繪)
        pos = event.position().toPoint()
        idx = self.indexAt(pos)
        on_btn = idx.isValid() and any(r.contains(pos) for r in PageDelegate._buttons(self.visualRect(idx)))
        self.viewport().setCursor(Qt.PointingHandCursor if on_btn else Qt.ArrowCursor)
        if idx.isValid():
            self.viewport().update(self.visualRect(idx))
        super().mouseMoveEvent(event)

    def _external(self, event) -> bool:
        return event.source() is not self and event.mimeData().hasUrls()

    def dragEnterEvent(self, event):
        if self._external(event):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if self._external(event):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if self._external(event):
            files = [u.toLocalFile() for u in event.mimeData().urls()]
            files = [f for f in files if f.lower().endswith(".pdf") and os.path.isfile(f)]
            idx = self.indexAt(event.position().toPoint())
            event.acceptProposedAction()
            if files:
                self.files_dropped.emit(files, idx.row() if idx.isValid() else self.count())
        else:
            super().dropEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_pressed.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() == 0:
            p = QPainter(self.viewport())
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.viewport().rect(), Qt.AlignCenter,
                       "加入 PDF 後，所有頁面會以縮圖顯示在這裡\n拖曳縮圖即可調整順序")


# ============================================================================
#  大圖預覽
# ============================================================================

def render_page(spec: dict, px: int) -> QImage:
    """把一頁算成最長邊 px 的圖 (含使用者設定的旋轉)"""
    doc = _open_pdf(spec["src"])
    try:
        w, h, stride, data = T.render_thumbnail(doc, spec["page"], px)
    finally:
        doc.close()
    img = QImage(data, w, h, stride, QImage.Format_RGB888).copy()
    return img.transformed(QTransform().rotate(spec["rotate"])) if spec["rotate"] else img


class PreviewDialog(QDialog):
    def __init__(self, spec: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("頁面預覽" if spec.get("blank") else
                            f"{os.path.basename(spec['src'])} － 原第 {spec['page'] + 1} 頁")
        lay = QVBoxLayout(self)
        label = QLabel(self)
        label.setAlignment(Qt.AlignCenter)
        if spec.get("blank"):
            label.setText("（空白頁）")
        else:
            label.setPixmap(QPixmap.fromImage(render_page(spec, 1000)))
        scroll = QScrollArea(self)
        scroll.setWidget(label)
        scroll.setWidgetResizable(True)
        lay.addWidget(scroll)
        self.resize(760, 900)


# ============================================================================
#  頁面本體
# ============================================================================

class OrganizePage(QWidget):
    run_requested = Signal(str)

    def __init__(self, tool: Tool, log, parent=None):
        super().__init__(parent)
        self.tool = tool
        self._log = log
        self.setObjectName("page")
        self.thumbs: Dict[Key, QImage] = {}
        self.sources: List[str] = []           # 依加入順序，決定來源顏色 / 字母
        self._history: List[List[dict]] = []
        self._last: List[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 12)
        lay.setSpacing(12)
        lay.addLayout(make_page_header(self, tool.icon, tool.name, tool.description, help_id=tool.id))

        dz = DropZone(tool.exts, "拖曳 PDF 至此處（可一次加入多個，頁面會接在最後）", self)
        dz.setMinimumHeight(76)
        dz.files_dropped.connect(lambda files: self.add_files(files))
        lay.addWidget(dz)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.buttons: Dict[str, QPushButton] = {}
        for key, text, tip, slot in (
            ("add", "＋ 加入 PDF", "", self.browse),
            ("left", "↺ 左轉", "逆時針旋轉選取的頁面", lambda: self.rotate_selected(270)),
            ("right", "↻ 右轉", "順時針旋轉選取的頁面", lambda: self.rotate_selected(90)),
            ("delete", "🗑 刪除", "刪除選取的頁面 (Delete)", self.delete_selected),
            ("blank", "＋ 空白頁", "在選取頁面之後插入空白頁", self.insert_blank),
            ("reverse", "⇅ 反轉順序", "選取 2 頁以上時只反轉選取範圍", self.reverse),
            ("undo", "↶ 復原", "復原上一步 (Ctrl+Z)", self.undo),
            ("clear", "清空", "移除所有頁面（可復原）", self.clear),
        ):
            b = QPushButton(text, self)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            bar.addWidget(b)
            self.buttons[key] = b
        bar.addStretch()
        self.lbl_count = QLabel("", self)
        self.lbl_count.setObjectName("countLabel")
        bar.addWidget(self.lbl_count)
        lay.addLayout(bar)

        self.grid = PageGrid(self)
        self.delegate = PageDelegate(self)
        self.grid.setItemDelegate(self.delegate)
        self.delegate.rotate_clicked.connect(lambda row: self._rotate_rows([row], 90))
        self.delegate.delete_clicked.connect(lambda row: self._delete_rows([row]))
        self.grid.files_dropped.connect(self.add_files)
        self.grid.delete_pressed.connect(self.delete_selected)
        self.delegate.preview_clicked.connect(lambda row: self.preview(self.grid.item(row)))
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        self.grid.model().rowsMoved.connect(lambda *_: self._changed())
        self.grid.itemSelectionChanged.connect(self._update_buttons)
        lay.addWidget(self.grid, 1)

        tip = QLabel("💡 拖曳縮圖調整順序；滑鼠移到縮圖上可按 🔍 放大預覽、"
                     "↻ 旋轉或 ✕ 刪除；Ctrl / Shift 可多選。加入多個 PDF 時以彩色字母標示來源。", self)
        tip.setObjectName("tip")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.run_btn = QPushButton(tool.action, self)
        self.run_btn.setObjectName("primaryBtn")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(lambda: self.run_requested.emit(tool.id))
        lay.addWidget(self.run_btn)

        sc = QShortcut(QKeySequence.Undo, self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.undo)

        self.loader = ThumbLoader(self)
        self.loader.loaded.connect(self._on_thumb)
        self.loader.failed.connect(lambda src, msg: self._log(f"✖ 縮圖載入失敗：{msg}"))
        self._update_buttons()

    # ---------------------------------------------------------------- MainWindow 介面
    def specs(self) -> List[dict]:
        return [dict(self.grid.item(i).data(ROLE)) for i in range(self.grid.count())]

    def validate(self) -> Optional[str]:
        if self.grid.count() == 0:
            return "請先加入 PDF，並保留至少 1 頁。"
        return None

    def option_values(self) -> dict:
        pages = [{k: v for k, v in s.items() if not k.startswith("_")} for s in self.specs()]
        return {"pages": pages}

    def input_files(self) -> List[str]:
        used = {s["src"] for s in self.specs() if not s.get("blank")}
        return [s for s in self.sources if s in used]

    def default_output_path(self) -> str:
        files = self.input_files()
        if not files:
            return os.path.join(os.path.expanduser("~"), self.tool.default_output)
        stem = os.path.splitext(os.path.basename(files[0]))[0]
        return os.path.join(os.path.dirname(files[0]), f"{stem}_organized.pdf")

    def summary(self) -> str:
        return f"{self.grid.count()} 頁（來自 {len(self.input_files())} 個檔案）"

    def shutdown(self):
        self.loader.stop()

    # ---------------------------------------------------------------- 加入 / 清空
    def browse(self):
        files, _ = QFileDialog.getOpenFileNames(self, "選擇 PDF", "", "PDF 檔案 (*.pdf)")
        if files:
            self.add_files(files)

    def add_files(self, files: List[str], at: Optional[int] = None):
        row = self.grid.count() if at is None else at
        added_pages = 0
        for f in files:
            f = os.path.normpath(os.path.abspath(f))
            try:
                doc = _open_pdf(f)
                sizes = [(pg.rect.width, pg.rect.height) for pg in doc]
                doc.close()
            except Exception as e:
                self._log(f"✖ {friendly_error(e, f)}")
                continue
            if not sizes:
                self._log(f"✖ 「{os.path.basename(f)}」沒有任何頁面")
                continue
            if f not in self.sources:
                self.sources.append(f)
            for pno, (w, h) in enumerate(sizes):
                self._insert_item(row, {"src": f, "page": pno, "rotate": 0, "_w": w, "_h": h})
                row += 1
            missing = [p for p in range(len(sizes)) if (f, p) not in self.thumbs]
            if missing:
                self.loader.enqueue(f, missing)
            added_pages += len(sizes)
            self._log(f"已加入「{os.path.basename(f)}」共 {len(sizes)} 頁")
        if added_pages:
            self._changed()

    def clear(self):
        if self.grid.count():
            self.grid.clear()
            self._changed()

    # ---------------------------------------------------------------- 編輯動作
    def _selected_rows(self) -> List[int]:
        return sorted(self.grid.row(i) for i in self.grid.selectedItems())

    def rotate_selected(self, angle: int):
        self._rotate_rows(self._selected_rows(), angle)

    def _rotate_rows(self, rows: List[int], angle: int):
        for r in rows:
            item = self.grid.item(r)
            spec = dict(item.data(ROLE))
            spec["rotate"] = (spec["rotate"] + angle) % 360
            item.setData(ROLE, spec)
        if rows:
            self._changed()

    def delete_selected(self):
        self._delete_rows(self._selected_rows())

    def _delete_rows(self, rows: List[int]):
        for r in sorted(rows, reverse=True):
            self.grid.takeItem(r)
        if rows:
            self._changed()

    def insert_blank(self):
        rows = self._selected_rows()
        ref = self.grid.item(rows[-1]) if rows else (self.grid.item(self.grid.count() - 1) if self.grid.count() else None)
        w, h = 595.0, 842.0
        if ref is not None:
            s = ref.data(ROLE)
            w, h = s.get("_w", w), s.get("_h", h)
            if s["rotate"] in (90, 270):
                w, h = h, w
        at = rows[-1] + 1 if rows else self.grid.count()
        self._insert_item(at, {"blank": True, "src": "", "page": -1, "rotate": 0,
                               "width": w, "height": h, "_w": w, "_h": h})
        self.grid.clearSelection()
        self.grid.item(at).setSelected(True)
        self._changed()

    def reverse(self):
        rows = self._selected_rows()
        if len(rows) < 2:
            rows = list(range(self.grid.count()))
        specs = [self.grid.item(r).data(ROLE) for r in rows]
        for r, spec in zip(rows, reversed(specs)):
            self.grid.item(r).setData(ROLE, spec)
        if len(rows) > 1:
            self._changed()

    def undo(self):
        if not self._history:
            return
        state = self._history.pop()
        self._rebuild(state)
        self._last = state
        self._refresh_count()
        self._update_buttons()

    def preview(self, item: QListWidgetItem):
        try:
            PreviewDialog(item.data(ROLE), self).exec()
        except Exception as e:
            self._log(f"✖ 預覽失敗：{friendly_error(e, item.data(ROLE).get('src', ''))}")

    def _context_menu(self, pos):
        item = self.grid.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            self.grid.clearSelection()
            item.setSelected(True)
        menu = QMenu(self)
        menu.addAction("↻ 順時針旋轉", lambda: self.rotate_selected(90))
        menu.addAction("↺ 逆時針旋轉", lambda: self.rotate_selected(270))
        menu.addAction("⟳ 旋轉 180°", lambda: self.rotate_selected(180))
        menu.addSeparator()
        menu.addAction("＋ 在後方插入空白頁", self.insert_blank)
        menu.addAction("🔍 放大預覽", lambda: self.preview(item))
        menu.addSeparator()
        menu.addAction("🗑 刪除", self.delete_selected)
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    # ---------------------------------------------------------------- 內部
    def _insert_item(self, row: int, spec: dict):
        item = QListWidgetItem()
        item.setData(ROLE, spec)
        item.setSizeHint(CELL)
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
        if not spec.get("blank"):
            item.setToolTip(f"{os.path.basename(spec['src'])}\n原第 {spec['page'] + 1} 頁")
        self.grid.insertItem(row, item)

    def _rebuild(self, state: List[dict]):
        self.grid.clear()
        for i, spec in enumerate(state):
            self._insert_item(i, dict(spec))

    def _changed(self):
        """每次編輯後記錄上一個狀態，供復原使用"""
        state = self.specs()
        if state != self._last:
            self._history.append(self._last)
            del self._history[:-UNDO_LIMIT]
            self._last = state
        self.grid.viewport().update()     # 頁碼依新順序重畫
        self._refresh_count()
        self._update_buttons()

    def _refresh_count(self):
        n = self.grid.count()
        files = len(self.input_files())
        self.lbl_count.setText(f"共 {n} 頁" + (f"・{files} 個檔案" if files > 1 else ""))

    def _update_buttons(self):
        has_sel = bool(self.grid.selectedItems())
        for k in ("left", "right", "delete"):
            self.buttons[k].setEnabled(has_sel)
        self.buttons["reverse"].setEnabled(self.grid.count() > 1)
        self.buttons["undo"].setEnabled(bool(self._history))
        self.buttons["clear"].setEnabled(self.grid.count() > 0)

    def _on_thumb(self, src: str, pno: int, img: QImage):
        self.thumbs[(src, pno)] = img
        self.grid.viewport().update()
