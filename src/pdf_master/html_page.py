"""HTML 轉 PDF 頁面：一般工具頁 + 網址輸入列。網址輸出到共用的「輸出位置」，未指定時存到「下載」。"""
import os
import re
from typing import List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QListWidgetItem, QPushButton

from . import html2pdf as H
from .tool_page import ToolPage
from .widgets import make_card


def default_download_dir() -> str:
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    return d if os.path.isdir(d) else os.path.expanduser("~")


class HtmlPage(ToolPage):
    def __init__(self, tool, log, parent=None):
        super().__init__(tool, log, parent)
        card, inner = make_card(self, "或輸入網址", horizontal=False)
        row = QHBoxLayout()
        self.url_edit = QLineEdit(card)
        self.url_edit.setPlaceholderText("例如：https://www.example.com/article（可一次貼上多行網址）")
        self.url_edit.returnPressed.connect(self.add_url_from_edit)
        b_add = QPushButton("＋ 加入網址", card)
        b_add.clicked.connect(self.add_url_from_edit)
        row.addWidget(self.url_edit, 1)
        row.addWidget(b_add)
        inner.addLayout(row)
        hint = QLabel("網址轉出的 PDF 會存到視窗下方「輸出位置」指定的資料夾；"
                      "選擇「與原始檔案相同的資料夾」時，存到「下載」資料夾。", card)
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        inner.addWidget(hint)
        # 插在拖放區之後 (0 = 標題, 1 = 拖放區)
        self.layout().insertWidget(2, card)

    def add_url_from_edit(self):
        # QLineEdit 貼上多行時換行可能被去掉，因此也在每個 http(s):// 前切開
        parts = [p for chunk in re.split(r"[\s,]+", self.url_edit.text())
                 for p in re.split(r"(?=https?://)", chunk) if p]
        n = self.add_urls(parts)
        if n:
            self.url_edit.clear()

    def add_urls(self, urls: List[str]) -> int:
        existing = set(self.file_list.paths())
        added = 0
        for raw in urls:
            url = H.normalize_url(raw)
            if not url or url in existing or not H.is_url(url):
                continue
            item = QListWidgetItem(f"🌐  {url}")
            item.setData(Qt.UserRole, url)
            item.setToolTip(url)
            self.file_list.addItem(item)
            existing.add(url)
            added += 1
        if added:
            self._log(f"已加入 {added} 個網址")
        return added

    def option_values(self) -> dict:
        values = super().option_values()
        values["url_dir"] = default_download_dir()       # 未指定輸出位置時，網址存到「下載」
        return values
