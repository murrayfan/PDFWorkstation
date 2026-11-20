"""使用教學視窗與「關於」視窗。"""
import html
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QTextBrowser, QVBoxLayout,
)

from . import APP_NAME, APP_NAME_EN, APP_TAGLINE, __version__
from .help_content import FAQ, OUTPUT_RULES, QUICK_START, SHORTCUTS, TOOL_HELP
from .registry import CATEGORIES, TOOLS

_CSS = """
body { font-family: 'Segoe UI', 'Microsoft JhengHei UI', sans-serif; font-size: 13px; color: #1e293b; }
h1 { font-size: 22px; color: #0f172a; margin: 4px 0 6px 0; }
h2 { font-size: 17px; color: #1d4ed8; margin: 26px 0 6px 0; padding-bottom: 4px; border-bottom: 1px solid #e2e8f0; }
h3 { font-size: 14px; color: #0f172a; margin: 18px 0 4px 0; }
p, li { line-height: 150%; }
.muted { color: #64748b; }
.note { background: #f0f9ff; color: #0c4a6e; padding: 6px 10px; }
.out { color: #334155; }
code { background: #f1f5f9; color: #0f172a; }
td { padding: 4px 10px 4px 0; vertical-align: top; }
.key { background: #f1f5f9; color: #0f172a; font-weight: 600; }
"""


def build_help_html() -> str:
    parts = [f"<html><head><style>{_CSS}</style></head><body>"]
    parts.append(f'<a name="start"></a><h1>{html.escape(APP_NAME)} 使用教學</h1>')
    parts.append(f'<p class="muted">{html.escape(APP_NAME_EN)} v{__version__}・{len(TOOLS)} 種工具・{APP_TAGLINE}</p>')
    parts.append("<h2>快速入門：4 個步驟</h2><ol>" + "".join(f"<li>{s}</li>" for s in QUICK_START) + "</ol>")
    parts.append('<a name="output"></a><h2>輸出檔案在哪裡？</h2><ul>'
                 + "".join(f"<li>{s}</li>" for s in OUTPUT_RULES) + "</ul>")
    for cat_id, cat_name in CATEGORIES:
        parts.append(f'<a name="cat-{cat_id}"></a><h2>{html.escape(cat_name)}</h2>')
        for tool in (t for t in TOOLS if t.category == cat_id):
            info = TOOL_HELP.get(tool.id, {})
            parts.append(f'<a name="tool-{tool.id}"></a><h3>{tool.icon} {html.escape(tool.name)}</h3>')
            parts.append(f'<p class="muted">{html.escape(tool.description)}</p>')
            steps = info.get("steps") or ["加入檔案。", "設定選項。", f"按「{tool.action}」。"]
            parts.append("<ol>" + "".join(f"<li>{s}</li>" for s in steps) + "</ol>")
            if info.get("output"):
                parts.append(f'<p class="out">📁 <b>輸出：</b>{info["output"]}</p>')
            if info.get("notes"):
                parts.append(f'<p class="note">💡 {info["notes"]}</p>')
    parts.append('<a name="faq"></a><h2>常見問題</h2>')
    for q, a in FAQ:
        parts.append(f"<h3>Q：{html.escape(q)}</h3><p>{html.escape(a)}</p>")
    parts.append('<a name="keys"></a><h2>快捷鍵</h2><table>')
    for k, v in SHORTCUTS:
        parts.append(f'<tr><td><span class="key">&nbsp;{html.escape(k)}&nbsp;</span></td><td>{html.escape(v)}</td></tr>')
    parts.append("</table><p>&nbsp;</p></body></html>")
    return "".join(parts)


class HelpDialog(QDialog):
    def __init__(self, parent=None, anchor: Optional[str] = None):
        super().__init__(parent)
        self.setObjectName("helpDialog")
        self.setWindowTitle(f"使用教學 － {APP_NAME}")
        self.resize(980, 720)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.nav = QListWidget(self)
        self.nav.setObjectName("helpNav")
        self.nav.setFixedWidth(220)
        self.nav.setFocusPolicy(Qt.NoFocus)
        for text, key, header in self._nav_entries():
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, key)
            if header:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.nav.addItem(item)
        self.nav.currentItemChanged.connect(lambda cur, _p: cur and self.goto(cur.data(Qt.UserRole)))
        lay.addWidget(self.nav)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        self.browser = QTextBrowser(self)
        self.browser.setObjectName("helpBrowser")
        self.browser.setOpenExternalLinks(False)
        self.browser.document().setDocumentMargin(24)
        self.browser.setHtml(build_help_html())
        right.addWidget(self.browser, 1)
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 8, 16, 12)
        bar.addStretch()
        close = QPushButton("關閉", self)
        close.clicked.connect(self.accept)
        bar.addWidget(close)
        right.addLayout(bar)
        lay.addLayout(right, 1)
        if anchor:
            self.select(anchor)

    @staticmethod
    def _nav_entries():
        yield "🚀  快速入門", "start", True
        yield "📁  輸出檔案在哪裡", "output", True
        for cat_id, cat_name in CATEGORIES:
            yield cat_name, f"cat-{cat_id}", True
            for t in (t for t in TOOLS if t.category == cat_id):
                yield f"      {t.icon}  {t.name}", f"tool-{t.id}", False
        yield "❓  常見問題", "faq", True
        yield "⌨️  快捷鍵", "keys", True

    def select(self, anchor: str):
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == anchor:
                self.nav.setCurrentRow(i)
                return
        self.goto(anchor)

    def goto(self, anchor: str):
        self.browser.scrollToAnchor(anchor)


def show_help(parent=None, tool_id: Optional[str] = None):
    HelpDialog(parent, f"tool-{tool_id}" if tool_id else "start").exec()


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aboutDialog")
        self.setWindowTitle(f"關於 {APP_NAME}")
        self.setFixedWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 26, 28, 20)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(14)
        logo = QLabel("PDF", self)
        logo.setObjectName("aboutLogo")
        logo.setAlignment(Qt.AlignCenter)
        logo.setFixedSize(56, 56)
        head.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        t = QLabel(APP_NAME, self)
        t.setObjectName("aboutTitle")
        e = QLabel(f"{APP_NAME_EN}　v{__version__}", self)
        e.setObjectName("aboutSub")
        names.addWidget(t)
        names.addWidget(e)
        head.addLayout(names, 1)
        lay.addLayout(head)
        lay.addSpacing(10)

        line = QFrame(self)
        line.setObjectName("aboutLine")
        line.setFixedHeight(1)
        lay.addWidget(line)
        lay.addSpacing(8)

        for icon, text in (
            ("🧰", f"{len(TOOLS)} 種 PDF 工具：整理、轉檔、編輯、簽署、比較與安全性"),
            ("🔒", "所有檔案都在這台電腦上處理，不會上傳到任何伺服器"),
            ("🛡️", "加密採用 AES-256；塗黑遮蔽會永久移除文字"),
            ("💼", "Word / PowerPoint 轉 PDF 需要安裝 Microsoft Office"),
            ("🌐", "HTML 轉 PDF 使用 Windows 內建的 Microsoft Edge"),
        ):
            row = QHBoxLayout()
            row.setSpacing(10)
            i = QLabel(icon, self)
            i.setFixedWidth(22)
            i.setAlignment(Qt.AlignTop)
            lbl = QLabel(text, self)
            lbl.setObjectName("aboutText")
            lbl.setWordWrap(True)
            row.addWidget(i)
            row.addWidget(lbl, 1)
            lay.addLayout(row)

        lay.addSpacing(14)
        bar = QHBoxLayout()
        b_help = QPushButton("📖 使用教學", self)
        b_help.clicked.connect(lambda: (self.accept(), show_help(self.parent())))
        b_ok = QPushButton("關閉", self)
        b_ok.setObjectName("primaryBtnSm")
        b_ok.setDefault(True)
        b_ok.clicked.connect(self.accept)
        bar.addWidget(b_help)
        bar.addStretch()
        bar.addWidget(b_ok)
        lay.addLayout(bar)
