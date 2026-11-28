"""依工具註冊表自動產生的工具頁：拖放區 + 檔案清單 + 選項 + 執行按鈕。"""
import os
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from .registry import Check, Choice, Text, Tool, option_enabled
from .widgets import DropZone, FileList, make_card, make_page_header

PAGE_PAD = 24


# ============================================================================
#  工具頁 (依註冊表自動產生)
# ============================================================================

class ToolPage(QWidget):
    run_requested = Signal(str)

    def __init__(self, tool: Tool, log, parent=None):
        super().__init__(parent)
        self.tool = tool
        self._log = log
        self.setObjectName("page")
        self.option_widgets: Dict[str, QWidget] = {}
        self.option_labels: Dict[str, QLabel] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(PAGE_PAD, 20, PAGE_PAD, 12)
        lay.setSpacing(12)

        lay.addLayout(make_page_header(self, tool.icon, tool.name, tool.description, help_id=tool.id))

        self.file_list = FileList(tool.reorderable, self)
        hint = "拖曳檔案至此處" + ("（可一次加入多個）" if tool.min_files > 1 or tool.combine else "")
        dz = DropZone(tool.exts, hint, self)
        dz.files_dropped.connect(self.add_files)
        lay.addWidget(dz)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        b_add = QPushButton("＋ 加入檔案", self)
        b_add.clicked.connect(self.browse)
        b_del = QPushButton("移除選取", self)
        b_del.clicked.connect(self.file_list.remove_selected)
        bar.addWidget(b_add)
        bar.addWidget(b_del)
        if tool.reorderable:
            for text, d in (("↑ 上移", -1), ("↓ 下移", 1)):
                b = QPushButton(text, self)
                b.clicked.connect(lambda _=False, d=d: self.move_item(d))
                bar.addWidget(b)
        bar.addStretch()
        lbl_count = QLabel("0 個檔案", self)
        lbl_count.setObjectName("countLabel")
        self.file_list.count_changed.connect(lambda n: lbl_count.setText(f"{n} 個檔案"))
        b_clear = QPushButton("清空", self)
        b_clear.setObjectName("linkBtn")
        b_clear.clicked.connect(self.file_list.clear)
        bar.addWidget(lbl_count)
        bar.addWidget(b_clear)
        lay.addLayout(bar)
        lay.addWidget(self.file_list, 1)

        if tool.options:
            lay.addWidget(self._build_options())
        if tool.tip:
            tip = QLabel("💡 " + tool.tip, self)
            tip.setObjectName("tip")
            tip.setWordWrap(True)
            lay.addWidget(tip)

        self.run_btn = QPushButton(tool.action, self)
        self.run_btn.setObjectName("primaryBtn")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(lambda: self.run_requested.emit(tool.id))
        lay.addWidget(self.run_btn)

    # ---------------------------------------------------------------- 選項
    def _build_options(self) -> QFrame:
        card, row = make_card(self, "選項", horizontal=False)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        r = 0
        for opt in self.tool.options:
            if isinstance(opt, Check):
                w = QCheckBox(opt.label, card)
                w.setChecked(opt.default)
                w.toggled.connect(self._refresh_enabled)
                grid.addWidget(w, r, 1)
            else:
                lbl = QLabel(opt.label, card)
                lbl.setObjectName("optLabel")
                self.option_labels[opt.key] = lbl
                if isinstance(opt, Choice):
                    w = QComboBox(card)
                    for text, value in opt.choices:
                        w.addItem(text, value)
                    w.currentIndexChanged.connect(self._refresh_enabled)
                else:
                    w = QLineEdit(card)
                    w.setText(opt.default)
                    w.setPlaceholderText(opt.placeholder)
                    if opt.password:
                        w.setEchoMode(QLineEdit.Password)
                grid.addWidget(lbl, r, 0)
                grid.addWidget(w, r, 1)
            self.option_widgets[opt.key] = w
            r += 1
        row.addLayout(grid)
        self._refresh_enabled()
        return card

    def option_values(self) -> dict:
        out = {}
        for opt in self.tool.options:
            w = self.option_widgets[opt.key]
            if isinstance(opt, Choice):
                out[opt.key] = w.currentData()
            elif isinstance(opt, Check):
                out[opt.key] = w.isChecked()
            else:
                out[opt.key] = w.text() if opt.password else w.text().strip()
        return out

    def _refresh_enabled(self, *_):
        values = self.option_values()
        for opt in self.tool.options:
            on = option_enabled(opt, values)
            self.option_widgets[opt.key].setVisible(on)
            if opt.key in self.option_labels:
                self.option_labels[opt.key].setVisible(on)

    def validate(self) -> Optional[str]:
        """回傳錯誤訊息；None 表示可以執行"""
        n = self.file_list.count()
        if n < self.tool.min_files:
            return f"「{self.tool.name}」需要至少 {self.tool.min_files} 個檔案，目前 {n} 個。"
        values = self.option_values()
        for opt in self.tool.options:
            if isinstance(opt, Text) and opt.required and option_enabled(opt, values) and not values[opt.key]:
                return f"請輸入「{opt.label}」。"
        return None

    # ---------------------------------------------------------------- MainWindow 介面 (與 OrganizePage 相同)
    def input_files(self) -> List[str]:
        return self.file_list.paths()

    def after_run(self, result: dict) -> None:
        """執行完成後：移除已成功處理的檔案，只留下失敗的方便重試；取消時清單不變。"""
        if result.get("cancelled"):
            return
        failed = [p for p, _ in result.get("failures", [])]
        if self.tool.combine:
            if not failed:                 # 合併類：全部檔案一起處理，成功才清空
                self.file_list.clear()
            return
        self.file_list.keep_only(failed)

    def default_output_path(self) -> str:
        return os.path.join(os.path.dirname(self.input_files()[0]), self.tool.default_output)

    def summary(self) -> str:
        return f"{self.file_list.count()} 個檔案"

    # ---------------------------------------------------------------- 檔案清單
    def add_files(self, files: List[str]):
        ok = [f for f in files if f.lower().endswith(tuple(self.tool.exts))]
        added = self.file_list.add_paths(ok)
        skipped = len(files) - added
        self._log(f"已加入 {added} 個檔案" + (f"（略過 {skipped} 個重複或不支援的檔案）" if skipped else ""))

    def browse(self):
        pattern = " ".join(f"*{e}" for e in self.tool.exts)
        files, _ = QFileDialog.getOpenFileNames(self, "選擇檔案", "", f"支援的檔案 ({pattern});;所有檔案 (*.*)")
        if files:
            self.add_files(files)

    def move_item(self, direction: int):
        lw = self.file_list
        row = lw.currentRow()
        new = row + direction
        if row >= 0 and 0 <= new < lw.count():
            item = lw.takeItem(row)
            lw.insertItem(new, item)
            lw.setCurrentRow(new)
