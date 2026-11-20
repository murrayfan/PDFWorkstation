"""HTML 轉 PDF 頁面：一般工具頁 + 網址輸入列 + 網址輸出資料夾。"""
import os
import re
from typing import List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidgetItem, QPushButton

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
        row2 = QHBoxLayout()
        lbl = QLabel("網址的 PDF 存到：", card)
        lbl.setObjectName("optLabel")
        self.dir_edit = QLineEdit(default_download_dir(), card)
        b_dir = QPushButton("瀏覽…", card)
        b_dir.clicked.connect(self.pick_dir)
        row2.addWidget(lbl)
        row2.addWidget(self.dir_edit, 1)
        row2.addWidget(b_dir)
        inner.addLayout(row2)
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

    def pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "選擇網址 PDF 的存放資料夾", self.dir_edit.text())
        if d:
            self.dir_edit.setText(os.path.normpath(d))

    def option_values(self) -> dict:
        values = super().option_values()
        edit = getattr(self, "dir_edit", None)          # 父類別建構時就會呼叫，此時尚未建立
        values["url_dir"] = (edit.text().strip() if edit else "") or default_download_dir()
        return values
