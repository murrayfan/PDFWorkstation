"""簽名：手寫 / 打字 / 上傳簽名 (存於本機簽名庫)，在頁面預覽上拖曳、縮放後寫入 PDF。"""
import datetime
import io
import os
import time
from typing import Dict, List, Optional

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGraphicsItem,
    QGraphicsObject, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListView, QListWidget, QStyledItemDelegate, QStyleOptionViewItem, QListWidgetItem, QPushButton, QRadioButton, QTabWidget, QVBoxLayout, QWidget,
)

from .errors import friendly_error
from .organize import ThumbLoader
from .pdf_tools import PDFMasterTools as T, _open_pdf
from .registry import Tool
from .widgets import DropZone, make_page_header

INK_COLORS = [("黑色", "#111827"), ("藍色", "#1d4ed8"), ("紅色", "#b91c1c")]
SCRIPT_FONTS = ["標楷體", "DFKai-SB", "Segoe Script", "Ink Free", "Lucida Handwriting", "Microsoft JhengHei"]
VIEW_ZOOM = 2.0            # 頁面預覽算圖倍率 (pt → px)


# ============================================================================
#  圖片工具 (Pillow，不依賴 Qt，可單獨測試)
# ============================================================================

def crop_transparent(png: bytes, pad: int = 4) -> bytes:
    """裁掉透明邊界；全透明時原樣回傳"""
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box:
        x0, y0, x1, y1 = box
        im = im.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def remove_white_background(data: bytes, threshold: int = 215) -> bytes:
    """把接近白色的像素轉為透明 (掃描或拍照的簽名)，並依 EXIF 轉正、限制最大尺寸"""
    from PIL import ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGBA")
    im.thumbnail((1600, 1600))
    gray = im.convert("L")
    # 亮度 >= threshold 全透明；以下依深淺漸變，保留筆觸的抗鋸齒邊緣
    alpha = gray.point(lambda v: 0 if v >= threshold else min(255, int((threshold - v) * 255 / max(threshold - 90, 1))))
    im.putalpha(Image.composite(alpha, Image.new("L", im.size, 0), im.getchannel("A")))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return crop_transparent(buf.getvalue())


def image_to_png(data: bytes) -> bytes:
    from PIL import ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGBA")
    im.thumbnail((1600, 1600))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def qimage_to_png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def png_size(png: bytes):
    with Image.open(io.BytesIO(png)) as im:
        return im.size


# ============================================================================
#  簽名庫 (本機資料夾)
# ============================================================================

LEGACY_APP_ID = "PDFMaster"         # 舊版名稱的資料夾，首次啟動時搬移簽名


def signature_dir() -> str:
    env = os.environ.get("PDFMASTER_SIG_DIR")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    base = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or os.path.expanduser("~/.pdfworkstation")
    d = os.path.join(base, "signatures")
    if not os.path.isdir(d):
        legacy = os.path.join(os.path.dirname(base), LEGACY_APP_ID, "signatures")
        if os.path.isdir(legacy) and os.path.normcase(legacy) != os.path.normcase(d):
            import shutil
            shutil.copytree(legacy, d, dirs_exist_ok=True)
    os.makedirs(d, exist_ok=True)
    return d


def list_signatures() -> List[str]:
    d = signature_dir()
    files = [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(".png")]
    return sorted(files, key=os.path.getmtime, reverse=True)


def save_signature(png: bytes) -> str:
    path = os.path.join(signature_dir(), f"sig_{time.time_ns()}.png")
    with open(path, "wb") as f:
        f.write(png)
    return path


# ============================================================================
#  建立簽名對話框：手寫 / 打字 / 上傳
# ============================================================================

class SignaturePad(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 200)
        self.setCursor(Qt.CrossCursor)
        self.strokes: List[List[QPointF]] = []
        self.color = QColor(INK_COLORS[0][1])
        self.width_px = 5.0          # 簽名縮小放到頁面後仍要有足夠筆畫粗細

    def clear(self):
        self.strokes.clear()
        self.update()
        self.changed.emit()

    def is_empty(self) -> bool:
        return not any(len(s) > 1 for s in self.strokes)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.strokes.append([e.position()])

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self.strokes:
            self.strokes[-1].append(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if self.strokes and len(self.strokes[-1]) == 1:          # 單點 → 小圓點
            p = self.strokes[-1][0]
            self.strokes[-1].append(p + QPointF(0.5, 0.5))
        self.update()
        self.changed.emit()

    def _draw(self, p: QPainter, scale: float = 1.0):
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(self.color, self.width_px * scale, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for pts in self.strokes:
            if len(pts) < 2:
                continue
            path = QPainterPath(pts[0] * scale)
            # 以中點二次曲線平滑筆跡
            for a, b in zip(pts[1:-1], pts[2:]):
                path.quadTo(a * scale, ((a + b) / 2) * scale)
            path.lineTo(pts[-1] * scale)
            p.drawPath(path)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#ffffff"))
        p.setPen(QPen(QColor("#cbd5e1"), 1, Qt.DashLine))
        y = int(self.height() * 0.72)
        p.drawLine(24, y, self.width() - 24, y)
        if self.is_empty():
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.rect().adjusted(0, 0, 0, -40), Qt.AlignCenter, "用滑鼠或觸控筆在此簽名")
        self._draw(p)

    def to_png(self) -> bytes:
        scale = 3.0                       # 以 3 倍解析度輸出，放大列印仍清晰
        img = QImage(self.size() * scale, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        self._draw(p, scale)
        p.end()
        return crop_transparent(qimage_to_png(img), pad=6)


def render_typed(text: str, family: str, color: str) -> bytes:
    font = QFont(family)
    font.setPixelSize(140)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(font)
    w = max(fm.horizontalAdvance(text) + 60, 10)
    h = fm.height() + 40
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, text)
    p.end()
    return crop_transparent(qimage_to_png(img), pad=6)


class SignatureDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("建立簽名")
        self.result_png: Optional[bytes] = None
        self._upload_raw: Optional[bytes] = None
        lay = QVBoxLayout(self)

        # 墨水顏色 (手寫 / 打字共用)
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("墨水顏色：", self))
        self.color_group = QButtonGroup(self)
        for i, (name, hexc) in enumerate(INK_COLORS):
            rb = QRadioButton(name, self)
            rb.setStyleSheet(f"color: {hexc}; font-weight: 600;")
            rb.setChecked(i == 0)
            self.color_group.addButton(rb, i)
            color_row.addWidget(rb)
        color_row.addStretch()
        self.color_group.idToggled.connect(self._color_changed)

        self.tabs = QTabWidget(self)
        # 手寫
        draw = QWidget()
        dl = QVBoxLayout(draw)
        self.pad = SignaturePad(draw)
        dl.addWidget(self.pad, 1)
        b_clear = QPushButton("清除重寫", draw)
        b_clear.clicked.connect(self.pad.clear)
        dl.addWidget(b_clear, 0, Qt.AlignRight)
        self.tabs.addTab(draw, "✍️ 手寫")
        # 打字
        typed = QWidget()
        tl = QVBoxLayout(typed)
        self.name_edit = QLineEdit(typed)
        self.name_edit.setPlaceholderText("輸入姓名")
        self.font_box = QComboBox(typed)
        families = set(QFontDatabase.families())
        for f in SCRIPT_FONTS:
            if f in families:
                self.font_box.addItem(f, f)
        if self.font_box.count() == 0:
            self.font_box.addItem(QFont().family(), QFont().family())
        self.typed_preview = QLabel(typed)
        self.typed_preview.setMinimumHeight(140)
        self.typed_preview.setAlignment(Qt.AlignCenter)
        self.typed_preview.setStyleSheet("background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px;")
        self.name_edit.textChanged.connect(self._update_typed)
        self.font_box.currentIndexChanged.connect(self._update_typed)
        tl.addWidget(self.name_edit)
        tl.addWidget(self.font_box)
        tl.addWidget(self.typed_preview, 1)
        self.tabs.addTab(typed, "🔤 打字")
        # 上傳
        up = QWidget()
        ul = QVBoxLayout(up)
        b_pick = QPushButton("選擇簽名圖片…", up)
        b_pick.clicked.connect(self._pick_image)
        self.chk_bg = QCheckBox("去除白色背景（適用於拍照或掃描的簽名）", up)
        self.chk_bg.setChecked(True)
        self.chk_bg.toggled.connect(self._update_upload)
        self.upload_preview = QLabel("尚未選擇圖片", up)
        self.upload_preview.setMinimumHeight(140)
        self.upload_preview.setAlignment(Qt.AlignCenter)
        self.upload_preview.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #f1f5f9, stop:1 #e2e8f0);"
            "border: 1px solid #e2e8f0; border-radius: 8px;")
        ul.addWidget(b_pick, 0, Qt.AlignLeft)
        ul.addWidget(self.chk_bg)
        ul.addWidget(self.upload_preview, 1)
        self.tabs.addTab(up, "🖼️ 上傳圖片")

        lay.addLayout(color_row)
        lay.addWidget(self.tabs, 1)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        btns.button(QDialogButtonBox.Ok).setText("儲存簽名")
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        btns.accepted.connect(self._accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self.resize(600, 400)

    def ink(self) -> str:
        return INK_COLORS[max(self.color_group.checkedId(), 0)][1]

    def _color_changed(self, *_):
        self.pad.color = QColor(self.ink())
        self.pad.update()
        self._update_typed()

    def _update_typed(self, *_):
        text = self.name_edit.text().strip()
        if not text:
            self.typed_preview.clear()
            return
        pm = QPixmap()
        pm.loadFromData(render_typed(text, self.font_box.currentData(), self.ink()))
        self.typed_preview.setPixmap(pm.scaled(QSize(520, 120), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _pick_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "選擇簽名圖片", "", "圖片 (*.png *.jpg *.jpeg *.bmp)")
        if path:
            with open(path, "rb") as f:
                self._upload_raw = f.read()
            self._update_upload()

    def _upload_png(self) -> Optional[bytes]:
        if not self._upload_raw:
            return None
        try:
            return remove_white_background(self._upload_raw) if self.chk_bg.isChecked() else image_to_png(self._upload_raw)
        except Exception:
            return None

    def _update_upload(self, *_):
        png = self._upload_png()
        if png is None:
            self.upload_preview.setText("無法讀取這張圖片" if self._upload_raw else "尚未選擇圖片")
            return
        pm = QPixmap()
        pm.loadFromData(png)
        self.upload_preview.setPixmap(pm.scaled(QSize(520, 140), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def build_png(self) -> Optional[bytes]:
        tab = self.tabs.currentIndex()
        if tab == 0:
            return None if self.pad.is_empty() else self.pad.to_png()
        if tab == 1:
            text = self.name_edit.text().strip()
            return render_typed(text, self.font_box.currentData(), self.ink()) if text else None
        return self._upload_png()

    def _accept(self):
        png = self.build_png()
        if png is None:
            return
        self.result_png = png
        self.accept()


# ============================================================================
#  頁面上可拖曳 / 縮放的簽名或文字
# ============================================================================

class PlacedItem(QGraphicsObject):
    removed = Signal(object)
    MARGIN = 14.0

    def __init__(self, data: dict, page_size):
        super().__init__()
        self.payload = dict(data)    # kind / png / text / color (避免與 QGraphicsItem.data() 撞名)
        self.page_w, self.page_h = page_size
        x0, y0, x1, y1 = data["rect"]
        self.w, self.h = x1 - x0, y1 - y0
        self.aspect = self.w / max(self.h, 0.01)
        self.pix = QPixmap()
        self.pix.loadFromData(data["png"] if data["kind"] == "image" else data["_preview"])
        self.setPos(x0, y0)
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemIsFocusable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self._resizing = False

    # 控制點大小以螢幕像素為準
    def _handle_r(self) -> float:
        views = self.scene().views() if self.scene() else []
        s = views[0].transform().m11() if views else 1.0
        return min(6.0 / max(s, 0.01), self.MARGIN - 1)

    def _handle_pos(self):
        return QPointF(self.w, self.h)

    def _close_pos(self):
        return QPointF(0, 0)          # 與右下角縮放點分處對角，小項目也不會重疊

    def boundingRect(self) -> QRectF:
        m = self.MARGIN
        return QRectF(-m, -m, self.w + 2 * m, self.h + 2 * m)

    def rect_points(self) -> list:
        p = self.pos()
        return [p.x(), p.y(), p.x() + self.w, p.y() + self.h]

    def to_data(self) -> dict:
        d = dict(self.payload)
        d["rect"] = self.rect_points()
        return d

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(QRectF(0, 0, self.w, self.h), self.pix, QRectF(self.pix.rect()))
        if self.isSelected():
            r = self._handle_r()
            pen = QPen(QColor("#2563eb"), 0, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(0, 0, self.w, self.h))
            p.setPen(QPen(QColor("#ffffff"), 0))
            p.setBrush(QColor("#2563eb"))
            p.drawEllipse(self._handle_pos(), r, r)
            p.setBrush(QColor("#dc2626"))
            c = self._close_pos()
            p.drawEllipse(c, r, r)
            p.setPen(QPen(QColor("#ffffff"), r * 0.28))
            k = r * 0.4
            p.drawLine(c + QPointF(-k, -k), c + QPointF(k, k))
            p.drawLine(c + QPointF(-k, k), c + QPointF(k, -k))

    def _near(self, pos: QPointF, target: QPointF) -> bool:
        d = pos - target
        return self.isSelected() and (d.x() ** 2 + d.y() ** 2) ** 0.5 <= self._handle_r() * 1.4

    def hoverMoveEvent(self, e):
        self.setCursor(Qt.SizeFDiagCursor if self._near(e.pos(), self._handle_pos())
                       else Qt.PointingHandCursor if self._near(e.pos(), self._close_pos()) else Qt.SizeAllCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):
        if self._near(e.pos(), self._close_pos()):
            self.removed.emit(self)
            e.accept()
            return
        if self._near(e.pos(), self._handle_pos()):
            self._resizing = True
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._resizing:
            self.resize_to(e.pos().x())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._resizing = False
        super().mouseReleaseEvent(e)

    def resize_to(self, width: float):
        """等比例縮放，並限制在頁面內"""
        p = self.pos()
        max_w = min(self.page_w - p.x(), (self.page_h - p.y()) * self.aspect)
        w = max(12.0, min(width, max_w))
        self.prepareGeometryChange()
        self.w, self.h = w, w / self.aspect
        self.update()

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            x = min(max(value.x(), 0.0), max(self.page_w - self.w, 0.0))
            y = min(max(value.y(), 0.0), max(self.page_h - self.h, 0.0))
            return QPointF(x, y)
        return super().itemChange(change, value)


class _IconAboveDelegate(QStyledItemDelegate):
    """單欄清單：縮圖在上、頁碼在下 (IconMode 在窄欄中排版不穩定)"""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.decorationPosition = QStyleOptionViewItem.Top
        option.displayAlignment = Qt.AlignHCenter | Qt.AlignVCenter

    def sizeHint(self, option, index):
        return QSize(100, 140)


class ZoomView(QGraphicsView):
    """Ctrl + 滾輪縮放 (放置小簽名時方便對準)；縮放後視窗大小改變時不自動重設"""

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.zoomed = False
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            s = self.transform().m11() * k
            if 0.2 <= s <= 8:
                self.scale(k, k)
                self.zoomed = True
            e.accept()
        else:
            super().wheelEvent(e)


# ============================================================================
#  簽名頁面
# ============================================================================

class SignPage(QWidget):
    run_requested = Signal(str)

    def __init__(self, tool: Tool, log, parent=None):
        super().__init__(parent)
        self.tool = tool
        self._log = log
        self.setObjectName("page")
        self.pdf_path: Optional[str] = None
        self.page_sizes: List[tuple] = []
        self.current = -1
        self.placements: Dict[int, List[dict]] = {}
        self.thumbs: Dict[tuple, QImage] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 12)
        lay.setSpacing(10)
        lay.addLayout(make_page_header(self, tool.icon, tool.name, tool.description, help_id=tool.id))

        file_row = QHBoxLayout()
        dz = DropZone(tool.exts, "拖曳要簽署的 PDF 至此處", self)
        dz.setMinimumHeight(64)
        dz.files_dropped.connect(lambda files: self.load_pdf(files[0]))
        file_row.addWidget(dz, 1)
        b_open = QPushButton("選擇 PDF…", self)
        b_open.clicked.connect(self.browse)
        file_row.addWidget(b_open)
        lay.addLayout(file_row)

        body = QHBoxLayout()
        body.setSpacing(10)
        # 左：頁面縮圖
        self.page_list = QListWidget(self)
        self.page_list.setObjectName("fileList")
        self.page_list.setIconSize(QSize(84, 110))
        self.page_list.setItemDelegate(_IconAboveDelegate(self.page_list))
        self.page_list.setFixedWidth(130)
        self.page_list.currentRowChanged.connect(self.show_page)
        body.addWidget(self.page_list)

        # 中：頁面預覽
        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor("#e2e8f0"))
        self.view = ZoomView(self.scene, self)
        self.view.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.view.setMinimumHeight(460)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setStyleSheet("border-radius: 10px;")
        body.addWidget(self.view, 1)

        # 右：簽名庫 + 動作
        side = QVBoxLayout()
        side.setSpacing(6)
        lbl = QLabel("我的簽名", self)
        lbl.setObjectName("sectionLabel")
        side.addWidget(lbl)
        self.sig_list = QListWidget(self)
        self.sig_list.setObjectName("fileList")
        self.sig_list.setViewMode(QListView.IconMode)
        self.sig_list.setIconSize(QSize(170, 60))
        self.sig_list.setMovement(QListView.Static)
        self.sig_list.setSpacing(4)
        self.sig_list.setFixedWidth(210)
        self.sig_list.setToolTip("點一下即放到目前頁面")
        self.sig_list.itemClicked.connect(lambda it: self.add_signature(it.data(Qt.UserRole)))
        side.addWidget(self.sig_list, 1)
        sig_btns = QHBoxLayout()
        b_new = QPushButton("＋ 新增簽名", self)
        b_new.setObjectName("primaryBtnSm")
        b_new.clicked.connect(self.new_signature)
        b_del = QPushButton("刪除", self)
        b_del.clicked.connect(self.delete_signature)
        sig_btns.addWidget(b_new, 1)
        sig_btns.addWidget(b_del)
        side.addLayout(sig_btns)
        side.addSpacing(8)
        lbl2 = QLabel("其他欄位", self)
        lbl2.setObjectName("sectionLabel")
        side.addWidget(lbl2)
        b_date = QPushButton("📅 加入日期", self)
        b_date.clicked.connect(self.add_date)
        b_text = QPushButton("🔤 加入文字", self)
        b_text.clicked.connect(self.add_text)
        side.addWidget(b_date)
        side.addWidget(b_text)
        side.addSpacing(8)
        lbl3 = QLabel("選取的項目", self)
        lbl3.setObjectName("sectionLabel")
        side.addWidget(lbl3)
        self.b_all = QPushButton("📄 複製到所有頁面", self)
        self.b_all.setToolTip("例如每頁都要簽名縮寫")
        self.b_all.clicked.connect(self.copy_to_all_pages)
        self.b_remove = QPushButton("🗑 移除", self)
        self.b_remove.clicked.connect(self.remove_selected)
        side.addWidget(self.b_all)
        side.addWidget(self.b_remove)
        body.addLayout(side)
        lay.addLayout(body, 1)

        self.lbl_info = QLabel("", self)
        self.lbl_info.setObjectName("countLabel")
        lay.addWidget(self.lbl_info)
        tip = QLabel("💡 點選右側簽名放到頁面上，再拖曳移動；拉右下角藍點等比例縮放，按左上紅色 ✕ 或 Delete 移除；"
                     "Ctrl + 滾輪可放大頁面。"
                     "簽名會保存在本機，下次可直接使用。", self)
        tip.setObjectName("tip")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.run_btn = QPushButton(tool.action, self)
        self.run_btn.setObjectName("primaryBtn")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(lambda: self.run_requested.emit(tool.id))
        lay.addWidget(self.run_btn)

        sc = QShortcut(QKeySequence.Delete, self.view)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.remove_selected)
        self.scene.selectionChanged.connect(self._update_buttons)

        self.loader = ThumbLoader(self)
        self.loader.loaded.connect(self._on_thumb)
        self.reload_signatures()
        self._update_buttons()

    # ---------------------------------------------------------------- MainWindow 介面
    def validate(self) -> Optional[str]:
        if not self.pdf_path:
            return "請先選擇要簽署的 PDF。"
        if not self.all_placements():
            return "尚未放置任何簽名或文字。請在右側點選簽名，放到頁面上。"
        return None

    def all_placements(self) -> List[dict]:
        self._store_current()
        out = []
        for pno in sorted(self.placements):
            for d in self.placements[pno]:
                out.append({k: v for k, v in d.items() if not k.startswith("_")} | {"page": pno})
        return out

    def option_values(self) -> dict:
        return {"placements": self.all_placements()}

    def input_files(self) -> List[str]:
        return [self.pdf_path] if self.pdf_path else []

    def default_output_path(self) -> str:
        return self.pdf_path or ""

    def summary(self) -> str:
        n = len(self.all_placements())
        return f"{os.path.basename(self.pdf_path or '')}，{n} 個簽名 / 文字"

    def shutdown(self):
        self.loader.stop()

    # ---------------------------------------------------------------- 載入 PDF
    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "選擇 PDF", "", "PDF 檔案 (*.pdf)")
        if path:
            self.load_pdf(path)

    def load_pdf(self, path: str):
        path = os.path.normpath(os.path.abspath(path))
        try:
            doc = _open_pdf(path)
            sizes = [(pg.rect.width, pg.rect.height) for pg in doc]
            doc.close()
        except Exception as e:
            self._log(f"✖ {friendly_error(e, path)}")
            return
        if not sizes:
            self._log(f"✖ 「{os.path.basename(path)}」沒有任何頁面")
            return
        self.loader.clear()
        self.pdf_path, self.page_sizes = path, sizes
        self.placements = {}
        self.current = -1
        self.thumbs = {}
        self.page_list.blockSignals(True)
        self.page_list.clear()
        for i in range(len(sizes)):
            it = QListWidgetItem(f"{i + 1}")
            it.setTextAlignment(Qt.AlignCenter)
            self.page_list.addItem(it)
        self.page_list.blockSignals(False)
        self.loader.enqueue(path, list(range(len(sizes))))
        self._log(f"已開啟「{os.path.basename(path)}」共 {len(sizes)} 頁")
        self.page_list.setCurrentRow(0)

    def _on_thumb(self, src: str, pno: int, img: QImage):
        if src != self.pdf_path or pno >= self.page_list.count():
            return
        self.page_list.item(pno).setIcon(QIcon(QPixmap.fromImage(img)))

    # ---------------------------------------------------------------- 頁面切換 / 繪製
    def _items(self) -> List[PlacedItem]:
        return [i for i in self.scene.items() if isinstance(i, PlacedItem)]

    def _store_current(self):
        if self.current >= 0:
            self.placements[self.current] = [i.to_data() for i in reversed(self._items())]
            if not self.placements[self.current]:
                del self.placements[self.current]

    def show_page(self, pno: int):
        if pno < 0 or not self.pdf_path:
            return
        self._store_current()
        self.current = pno
        self.scene.clear()
        w, h = self.page_sizes[pno]
        try:
            doc = _open_pdf(self.pdf_path)
            try:
                tw, th, stride, data = T.render_thumbnail(doc, pno, int(max(w, h) * VIEW_ZOOM))
            finally:
                doc.close()
            img = QImage(data, tw, th, stride, QImage.Format_RGB888).copy()
            bg = QGraphicsPixmapItem(QPixmap.fromImage(img))
            bg.setTransformationMode(Qt.SmoothTransformation)
            bg.setScale(w / tw)
            bg.setZValue(-1)
            self.scene.addItem(bg)
        except Exception as e:
            self._log(f"✖ 無法顯示第 {pno + 1} 頁：{friendly_error(e, self.pdf_path)}")
        self.scene.setSceneRect(QRectF(0, 0, w, h))
        for d in self.placements.get(pno, []):
            self._add_item(d)
        self._fit(force=True)
        self._refresh_marks()

    def _fit(self, force: bool = False):
        if force:
            self.view.zoomed = False
        if self.current >= 0 and not self.view.zoomed:
            self.view.fitInView(self.scene.sceneRect().adjusted(-8, -8, 8, 8), Qt.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _add_item(self, data: dict) -> PlacedItem:
        item = PlacedItem(data, self.page_sizes[self.current])
        item.removed.connect(self._remove_item)
        self.scene.addItem(item)
        return item

    def _remove_item(self, item: PlacedItem):
        self.scene.removeItem(item)
        item.deleteLater()
        self._store_current()
        self._refresh_marks()
        self._update_buttons()

    def _place_new(self, data: dict, width: float):
        """在目前頁面中央放置新項目並選取"""
        if self.current < 0:
            self._log("⚠ 請先選擇要簽署的 PDF")
            return None
        pw, ph = self.page_sizes[self.current]
        width = min(width, pw * 0.8)
        height = width / data["_aspect"]
        if height > ph * 0.5:
            height = ph * 0.5
            width = height * data["_aspect"]
        x, y = (pw - width) / 2, (ph - height) / 2
        data["rect"] = [x, y, x + width, y + height]
        self.scene.clearSelection()
        item = self._add_item(data)
        item.setSelected(True)
        self.view.setFocus()
        self._store_current()
        self._refresh_marks()
        return item

    # ---------------------------------------------------------------- 簽名 / 文字
    def reload_signatures(self):
        self.sig_list.clear()
        for path in list_signatures():
            pm = QPixmap(path)
            if pm.isNull():
                continue
            it = QListWidgetItem(QIcon(pm.scaled(QSize(170, 60), Qt.KeepAspectRatio, Qt.SmoothTransformation)), "")
            it.setData(Qt.UserRole, path)
            it.setSizeHint(QSize(184, 70))
            self.sig_list.addItem(it)

    def new_signature(self):
        dlg = SignatureDialog(self)
        if dlg.exec() and dlg.result_png:
            path = save_signature(dlg.result_png)
            self.reload_signatures()
            self.add_signature(path)

    def delete_signature(self):
        it = self.sig_list.currentItem()
        if it is None:
            return
        try:
            os.remove(it.data(Qt.UserRole))
        except OSError:
            pass
        self.reload_signatures()

    def add_signature(self, path: str):
        with open(path, "rb") as f:
            png = f.read()
        w, h = png_size(png)
        return self._place_new({"kind": "image", "png": png, "_aspect": w / max(h, 1)}, width=150)

    def add_text_item(self, text: str, color=(0, 0, 0), height: float = 16.0):
        preview, w, h = T.render_text_png(text, color)
        return self._place_new({"kind": "text", "text": text, "color": color, "_preview": preview,
                                "_aspect": w / h}, width=height * w / h)

    def add_date(self):
        return self.add_text_item(datetime.date.today().strftime("%Y/%m/%d"))

    def add_text(self):
        text, ok = QInputDialog.getText(self, "加入文字", "要放到頁面上的文字（例如姓名、職稱）：")
        if ok and text.strip():
            self.add_text_item(text.strip())

    def selected_items(self) -> List[PlacedItem]:
        return [i for i in self.scene.selectedItems() if isinstance(i, PlacedItem)]

    def remove_selected(self):
        for item in self.selected_items():
            self._remove_item(item)

    def copy_to_all_pages(self):
        items = self.selected_items()
        if not items:
            return
        self._store_current()
        count = 0
        for pno, (pw, ph) in enumerate(self.page_sizes):
            if pno == self.current:
                continue
            for item in items:
                d = item.to_data()
                x0, y0, x1, y1 = d["rect"]
                w, h = x1 - x0, y1 - y0
                if w > pw or h > ph:            # 頁面較小時等比例縮小
                    k = min(pw / w, ph / h)
                    w, h = w * k, h * k
                x0, y0 = min(x0, pw - w), min(y0, ph - h)
                d["rect"] = [x0, y0, x0 + w, y0 + h]
                self.placements.setdefault(pno, []).append(d)
                count += 1
        self._refresh_marks()
        self._log(f"已複製 {len(items)} 個項目到其他 {len(self.page_sizes) - 1} 頁")

    # ---------------------------------------------------------------- 狀態
    def _refresh_marks(self):
        counts = {p: len(v) for p, v in self.placements.items()}
        if self.current >= 0:
            counts[self.current] = len(self._items())
        for i in range(self.page_list.count()):
            n = counts.get(i, 0)
            self.page_list.item(i).setText(f"{i + 1}" + (f"  ✍{n}" if n else ""))
        total = sum(counts.values())
        if self.pdf_path:
            self.lbl_info.setText(f"{os.path.basename(self.pdf_path)}・第 {self.current + 1} / {len(self.page_sizes)} 頁"
                                  f"・已放置 {total} 個項目")

    def _update_buttons(self):
        has = bool(self.selected_items())
        self.b_all.setEnabled(has and len(self.page_sizes) > 1)
        self.b_remove.setEnabled(has)
