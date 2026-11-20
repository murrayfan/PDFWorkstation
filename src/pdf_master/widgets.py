"""可重用的 UI 元件：拖放區、檔案清單、卡片容器。"""
import os
import tempfile
from typing import List, Optional

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPainter, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout,
)


def write_check_icon() -> str:
    """產生核取方塊打勾用的 SVG（QSS 無法內嵌 data URI，故寫到暫存目錄）"""
    path = os.path.join(tempfile.gettempdir(), "pdfmaster_check.svg")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
                '<path d="M3.5 8.5l3 3 6-7" fill="none" stroke="#ffffff" '
                'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            )
    return path.replace("\\", "/")


class DropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self, accepted_exts: List[str], hint_text: str = "將檔案拖曳至此處", parent=None):
        super().__init__(parent)
        self.accepted_exts = [e.lower() for e in accepted_exts]
        self.setAcceptDrops(True)
        self.setObjectName("dropZone")
        self.setProperty("active", False)
        self.setMinimumHeight(96)

        layout = QHBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(14)

        icon = QLabel("📥", self)
        icon.setObjectName("dropIcon")
        layout.addWidget(icon)

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        lbl_text = QLabel(hint_text, self)
        lbl_text.setObjectName("dropText")
        lbl_sub = QLabel("支援格式：" + "  ".join(self.accepted_exts), self)
        lbl_sub.setObjectName("dropSub")
        text_box.addWidget(lbl_text)
        text_box.addWidget(lbl_sub)
        layout.addLayout(text_box)

    def _set_active(self, on: bool):
        self.setProperty("active", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def _accepted(self, path: str) -> bool:
        return path.lower().endswith(tuple(self.accepted_exts))

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls() and any(self._accepted(u.toLocalFile()) for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self._set_active(True)
            return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._set_active(False)

    def dropEvent(self, event: QDropEvent):
        self._set_active(False)
        files = [u.toLocalFile() for u in event.mimeData().urls()]
        files = [p for p in files if self._accepted(p) and os.path.isfile(p)]
        if files:
            self.files_dropped.emit(files)


class FileList(QListWidget):
    """顯示檔名、tooltip 顯示完整路徑；空清單時顯示提示；Delete 鍵移除選取項目。"""
    count_changed = Signal(int)

    def __init__(self, reorderable: bool, parent=None):
        super().__init__(parent)
        m = self.model()
        m.rowsInserted.connect(self._emit_count)
        m.rowsRemoved.connect(self._emit_count)
        m.modelReset.connect(self._emit_count)
        self.setObjectName("fileList")
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setMinimumHeight(110)
        if reorderable:
            self.setDragDropMode(QAbstractItemView.InternalMove)
            self.setDefaultDropAction(Qt.MoveAction)
        self.placeholder = "尚未加入任何檔案" + ("（可拖曳項目調整順序）" if reorderable else "")

    def sizeHint(self) -> QSize:
        # 預設 QListWidget 建議高度過大，會讓頁面在一般視窗尺寸下就出現捲軸；剩餘空間由 stretch 分配
        return QSize(320, 120)

    def _emit_count(self, *_):
        # 視窗關閉時清單銷毀也會觸發 rowsRemoved，此時不可再存取 C++ 物件
        try:
            self.count_changed.emit(self.count())
        except RuntimeError:
            pass

    def paths(self) -> List[str]:
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]

    def add_paths(self, files: List[str]) -> int:
        existing = set(self.paths())
        added = 0
        for f in files:
            f = os.path.normpath(f)
            if f in existing:
                continue
            item = QListWidgetItem(f"{os.path.basename(f)}    —  {os.path.dirname(f)}")
            item.setData(Qt.UserRole, f)
            item.setToolTip(f)
            self.addItem(item)
            existing.add(f)
            added += 1
        return added

    def remove_selected(self):
        for item in self.selectedItems():
            self.takeItem(self.row(item))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.remove_selected()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() == 0:
            p = QPainter(self.viewport())
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.viewport().rect(), Qt.AlignCenter, self.placeholder)


def make_page_header(parent, icon: str, name: str, desc: str, help_id: Optional[str] = None) -> QHBoxLayout:
    """工具頁頂端：大圖示 + 標題 + 說明 (+ 右上「使用說明」按鈕，開啟教學並跳到該工具)"""
    head = QHBoxLayout()
    head.setSpacing(12)
    lbl_icon = QLabel(icon, parent)
    lbl_icon.setObjectName("pageIcon")
    head.addWidget(lbl_icon, 0, Qt.AlignTop)
    box = QVBoxLayout()
    box.setSpacing(2)
    lbl_title = QLabel(name, parent)
    lbl_title.setObjectName("pageTitle")
    lbl_desc = QLabel(desc, parent)
    lbl_desc.setObjectName("pageDesc")
    lbl_desc.setWordWrap(True)
    box.addWidget(lbl_title)
    box.addWidget(lbl_desc)
    head.addLayout(box, 1)
    if help_id:
        from PySide6.QtWidgets import QPushButton
        btn = QPushButton("❓ 使用說明", parent)
        btn.setObjectName("helpBtn")
        btn.setCursor(Qt.PointingHandCursor)

        def open_help():
            from .help_dialog import show_help   # 延遲匯入，避免與 registry 循環相依
            show_help(parent.window(), help_id)
        btn.clicked.connect(open_help)
        head.addWidget(btn, 0, Qt.AlignTop)
    return head


def make_card(parent=None, title: Optional[str] = None, horizontal: bool = True):
    """白底圓角卡片；回傳 (frame, 內容 layout)"""
    frame = QFrame(parent)
    frame.setObjectName("card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(16, 12, 16, 12)
    outer.setSpacing(8)
    if title:
        lbl = QLabel(title, frame)
        lbl.setObjectName("cardTitle")
        outer.addWidget(lbl)
    inner = QHBoxLayout() if horizontal else QVBoxLayout()
    inner.setSpacing(10)
    outer.addLayout(inner)
    return frame, inner
