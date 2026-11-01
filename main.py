import sys
import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QProgressBar, QFileDialog, QPlainTextEdit,
    QCheckBox, QRadioButton, QButtonGroup, QListWidget, QFrame,
    QComboBox, QMessageBox
)

from converter import ExcelConverter

class WorkerSignals(QObject):
    progress = Signal(dict)
    finished = Signal(list)
    error = Signal(str)

class ConvertWorker(QThread):
    def __init__(
        self,
        file_paths: List[str],
        output_dir: Optional[str] = None,
        include_hidden: bool = False,
        engine: str = "auto",
        orientation: str = "auto",
        fit_to_page_wide: bool = True,
        no_wrap: bool = True,
        font_scale: float = 1.0,
        show_gridlines: bool = True
    ):
        super().__init__()
        self.file_paths = file_paths
        self.output_dir = output_dir
        self.include_hidden = include_hidden
        self.engine = engine
        self.orientation = orientation
        self.fit_to_page_wide = fit_to_page_wide
        self.no_wrap = no_wrap
        self.font_scale = font_scale
        self.show_gridlines = show_gridlines
        self.signals = WorkerSignals()

    def run(self):
        all_generated = []
        try:
            for file_idx, file_path in enumerate(self.file_paths, start=1):
                self.signals.progress.emit({
                    "type": "batch_file_started",
                    "file_idx": file_idx,
                    "total_files": len(self.file_paths),
                    "file": file_path
                })
                
                target_dir = self.output_dir if self.output_dir else os.path.dirname(os.path.abspath(file_path))
                
                def on_progress(info):
                    self.signals.progress.emit(info)

                pdfs = ExcelConverter.convert_file(
                    excel_path=file_path,
                    output_dir=target_dir,
                    include_hidden=self.include_hidden,
                    engine=self.engine,
                    orientation=self.orientation,
                    fit_to_page_wide=self.fit_to_page_wide,
                    no_wrap=self.no_wrap,
                    font_scale=self.font_scale,
                    show_gridlines=self.show_gridlines,
                    progress_callback=on_progress
                )
                all_generated.extend(pdfs)

            self.signals.finished.emit(all_generated)
        except Exception as e:
            self.signals.error.emit(str(e))

class DropArea(QFrame):
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setObjectName("dropArea")
        
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(4)
        
        self.icon_label = QLabel("📥", self)
        self.icon_label.setStyleSheet("font-size: 36px;")
        self.icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.icon_label)
        
        self.text_label = QLabel("將 Excel 檔案拖曳至此處", self)
        self.text_label.setAlignment(Qt.AlignCenter)
        self.text_label.setStyleSheet("color: #1e293b; font-size: 14px; font-weight: 600;")
        layout.addWidget(self.text_label)
        
        self.sub_label = QLabel("支援 .xlsx / .xls / .xlsm 格式", self)
        self.sub_label.setAlignment(Qt.AlignCenter)
        self.sub_label.setStyleSheet("color: #64748b; font-size: 12px;")
        layout.addWidget(self.sub_label)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            valid = any(url.toLocalFile().lower().endswith(('.xlsx', '.xls', '.xlsm')) for url in urls)
            if valid:
                event.acceptProposedAction()
                self.setStyleSheet("""
                    #dropArea {
                        border: 2px dashed #2563eb;
                        border-radius: 12px;
                        background-color: #eff6ff;
                    }
                """)
                return
        event.ignore()

    def dragLeaveEvent(self, event):
        self.reset_style()

    def dropEvent(self, event: QDropEvent):
        self.reset_style()
        files = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(('.xlsx', '.xls', '.xlsm')) and os.path.isfile(path):
                files.append(path)
        if files:
            self.files_dropped.emit(files)

    def reset_style(self):
        self.setStyleSheet("""
            #dropArea {
                border: 2px dashed #cbd5e1;
                border-radius: 12px;
                background-color: #f8fafc;
            }
            #dropArea:hover {
                border: 2px dashed #3b82f6;
                background-color: #f1f5f9;
            }
        """)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Excel 工作表轉 PDF 匯出工具 (清晰格線滿版版)")
        self.resize(800, 780)
        self.files_to_convert: List[str] = []
        self.worker: Optional[ConvertWorker] = None
        self.custom_output_dir = ""

        self.setup_ui()
        self.apply_styles()
        self.check_env()

    def setup_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(22, 18, 22, 18)
        main_layout.setSpacing(12)

        # 頂部標題區
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title_label = QLabel("Excel 工作表獨立 PDF 轉檔工具", self)
        title_label.setObjectName("appTitle")
        subtitle_label = QLabel("將每個工作表獨立匯出為清晰、滿版、帶格線且大字的 PDF 檔案", self)
        subtitle_label.setObjectName("appSubtitle")
        title_box.addWidget(title_label)
        title_box.addWidget(subtitle_label)
        main_layout.addLayout(title_box)

        # 拖曳區
        self.drop_area = DropArea(self)
        self.drop_area.files_dropped.connect(self.add_files)
        self.drop_area.setFixedHeight(110)
        self.drop_area.reset_style()
        main_layout.addWidget(self.drop_area)

        # 按鈕列
        file_btn_layout = QHBoxLayout()
        self.btn_select_files = QPushButton("📁 選擇檔案...", self)
        self.btn_select_files.clicked.connect(self.choose_files)
        
        self.btn_clear_files = QPushButton("🗑️ 清空清單", self)
        self.btn_clear_files.clicked.connect(self.clear_files)
        
        self.lbl_file_count = QLabel("待處理檔案：0 個", self)
        self.lbl_file_count.setStyleSheet("color: #64748b; font-weight: 600;")

        file_btn_layout.addWidget(self.btn_select_files)
        file_btn_layout.addWidget(self.btn_clear_files)
        file_btn_layout.addStretch()
        file_btn_layout.addWidget(self.lbl_file_count)
        main_layout.addLayout(file_btn_layout)

        # 待處理檔案列表
        self.file_list = QListWidget(self)
        self.file_list.setFixedHeight(95)
        self.file_list.setObjectName("fileList")
        main_layout.addWidget(self.file_list)

        # 設定面板
        settings_frame = QFrame(self)
        settings_frame.setObjectName("cardFrame")
        settings_layout = QVBoxLayout(settings_frame)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(9)

        # 1. 輸出路徑選項
        lbl_dest = QLabel("輸出路徑設定：", self)
        lbl_dest.setStyleSheet("font-weight: 600; color: #334155;")
        settings_layout.addWidget(lbl_dest)

        dest_row = QHBoxLayout()
        self.radio_same_dir = QRadioButton("儲存至 Excel 原檔案目錄", self)
        self.radio_same_dir.setChecked(True)
        self.radio_custom_dir = QRadioButton("指定輸出資料夾：", self)
        self.dir_group = QButtonGroup(self)
        self.dir_group.addButton(self.radio_same_dir)
        self.dir_group.addButton(self.radio_custom_dir)
        self.radio_custom_dir.toggled.connect(self.toggle_custom_dir)

        dest_row.addWidget(self.radio_same_dir)
        dest_row.addWidget(self.radio_custom_dir)
        dest_row.addStretch()
        settings_layout.addLayout(dest_row)

        custom_row = QHBoxLayout()
        self.lbl_custom_path = QLabel("尚未選擇資料夾", self)
        self.lbl_custom_path.setStyleSheet("color: #94a3b8; font-style: italic;")
        self.btn_browse_dir = QPushButton("瀏覽...", self)
        self.btn_browse_dir.setEnabled(False)
        self.btn_browse_dir.clicked.connect(self.choose_output_dir)
        custom_row.addWidget(self.lbl_custom_path, stretch=1)
        custom_row.addWidget(self.btn_browse_dir)
        settings_layout.addLayout(custom_row)

        # 分隔線
        line = QFrame(self)
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        line.setStyleSheet("color: #e2e8f0;")
        settings_layout.addWidget(line)

        # 2. 版面與文字排版設定
        layout_opt_row = QHBoxLayout()
        
        lbl_orient = QLabel("紙張方向：", self)
        lbl_orient.setStyleSheet("font-weight: 600; color: #334155;")
        self.combo_orient = QComboBox(self)
        self.combo_orient.addItem("自動判斷 (寬表格自動橫向)", "auto")
        self.combo_orient.addItem("強制橫向 (Landscape)", "landscape")
        self.combo_orient.addItem("強制直向 (Portrait)", "portrait")

        lbl_scale = QLabel("字體縮放：", self)
        lbl_scale.setStyleSheet("font-weight: 600; color: #334155;")
        self.combo_scale = QComboBox(self)
        self.combo_scale.addItem("標準最佳大小 (100%)", 1.0)
        self.combo_scale.addItem("較大字體 (120%)", 1.2)
        self.combo_scale.addItem("特大字體 (140%)", 1.4)
        self.combo_scale.addItem("緊湊精巧 (85%)", 0.85)

        self.chk_fit_wide = QCheckBox("符合 1 頁寬", self)
        self.chk_fit_wide.setChecked(True)
        self.chk_fit_wide.setStyleSheet("font-weight: 600; color: #1e3a8a;")

        self.chk_nowrap = QCheckBox("防折行", self)
        self.chk_nowrap.setChecked(True)

        self.chk_gridlines = QCheckBox("保留格線", self)
        self.chk_gridlines.setChecked(True)
        self.chk_gridlines.setStyleSheet("font-weight: 600; color: #047857;")

        layout_opt_row.addWidget(lbl_orient)
        layout_opt_row.addWidget(self.combo_orient)
        layout_opt_row.addSpacing(8)
        layout_opt_row.addWidget(lbl_scale)
        layout_opt_row.addWidget(self.combo_scale)
        layout_opt_row.addSpacing(8)
        layout_opt_row.addWidget(self.chk_fit_wide)
        layout_opt_row.addWidget(self.chk_nowrap)
        layout_opt_row.addWidget(self.chk_gridlines)
        layout_opt_row.addStretch()
        settings_layout.addLayout(layout_opt_row)

        # 3. 轉檔引擎與常規選項
        adv_row = QHBoxLayout()
        lbl_engine = QLabel("轉檔引擎：", self)
        lbl_engine.setStyleSheet("font-weight: 600; color: #334155;")
        self.combo_engine = QComboBox(self)
        self.combo_engine.addItem("自動偵測 (Auto Detect)", "auto")
        self.combo_engine.addItem("微軟 Excel 原生引擎 (COM)", "com")
        self.combo_engine.addItem("內建獨立引擎 (免裝 Office)", "builtin")
        
        self.chk_hidden = QCheckBox("包含隱藏工作表", self)
        self.chk_auto_open = QCheckBox("完成後開啟資料夾", self)
        self.chk_auto_open.setChecked(True)

        adv_row.addWidget(lbl_engine)
        adv_row.addWidget(self.combo_engine)
        adv_row.addSpacing(16)
        adv_row.addWidget(self.chk_hidden)
        adv_row.addWidget(self.chk_auto_open)
        adv_row.addStretch()
        settings_layout.addLayout(adv_row)

        main_layout.addWidget(settings_frame)

        # 開始按鈕與進度條
        self.btn_start = QPushButton("🚀 開始轉換為 PDF", self)
        self.btn_start.setObjectName("startBtn")
        self.btn_start.setFixedHeight(44)
        self.btn_start.clicked.connect(self.start_conversion)
        main_layout.addWidget(self.btn_start)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(16)
        main_layout.addWidget(self.progress_bar)

        # 日誌輸出框
        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setObjectName("logView")
        self.log_view.setPlaceholderText("轉檔處理紀錄與進度日誌...")
        main_layout.addWidget(self.log_view)

    def check_env(self):
        has_excel = ExcelConverter.is_excel_installed()
        if has_excel:
            self.append_log("系統環境：已偵測到 Microsoft Excel 引擎，預設享有 100% 原版列印排版。")
        else:
            self.append_log("系統環境：未安裝微軟 Excel，自動採用「內建獨立引擎」，支援滿版大字與清晰格線。")

    def apply_styles(self):
        self.setStyleSheet("""
            QWidget {
                font-family: "Segoe UI", "Microsoft JhengHei", "PingFang TC", sans-serif;
                font-size: 13px;
                color: #1e293b;
                background-color: #f8fafc;
            }
            #appTitle {
                font-size: 20px;
                font-weight: 700;
                color: #0f172a;
            }
            #appSubtitle {
                font-size: 13px;
                color: #64748b;
            }
            #cardFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 10px;
            }
            #fileList {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 4px;
            }
            #logView {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                font-family: "Consolas", "Courier New", monospace;
                font-size: 12px;
                color: #334155;
            }
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 500;
                color: #334155;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
            }
            QPushButton:pressed {
                background-color: #e2e8f0;
            }
            QPushButton:disabled {
                background-color: #f8fafc;
                color: #cbd5e1;
                border-color: #e2e8f0;
            }
            #startBtn {
                background-color: #2563eb;
                color: #ffffff;
                font-size: 15px;
                font-weight: 600;
                border: none;
                border-radius: 8px;
            }
            #startBtn:hover {
                background-color: #1d4ed8;
            }
            #startBtn:pressed {
                background-color: #1e40af;
            }
            #startBtn:disabled {
                background-color: #93c5fd;
                color: #eff6ff;
            }
            QProgressBar {
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                background-color: #e2e8f0;
                text-align: center;
                font-size: 11px;
                font-weight: bold;
                color: #1e293b;
            }
            QProgressBar::chunk {
                background-color: #3b82f6;
                border-radius: 7px;
            }
            QComboBox {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 6px;
                min-width: 120px;
            }
        """)

    def add_files(self, paths: List[str]):
        new_added = 0
        for p in paths:
            if p not in self.files_to_convert:
                self.files_to_convert.append(p)
                self.file_list.addItem(f"{os.path.basename(p)}  ({p})")
                new_added += 1
        if new_added > 0:
            self.lbl_file_count.setText(f"待處理檔案：{len(self.files_to_convert)} 個")
            self.append_log(f"已加入 {new_added} 個 Excel 檔案")

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "選擇 Excel 檔案",
            "",
            "Excel 試算表 (*.xlsx *.xls *.xlsm);;所有檔案 (*.*)"
        )
        if files:
            self.add_files(files)

    def clear_files(self):
        self.files_to_convert.clear()
        self.file_list.clear()
        self.lbl_file_count.setText("待處理檔案：0 個")
        self.progress_bar.setValue(0)
        self.append_log("已清空待處理檔案清單")

    def toggle_custom_dir(self, enabled: bool):
        self.btn_browse_dir.setEnabled(enabled)
        if not enabled:
            self.lbl_custom_path.setText("尚未選擇資料夾")
            self.custom_output_dir = ""

    def choose_output_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾")
        if folder:
            self.custom_output_dir = folder
            self.lbl_custom_path.setText(folder)
            self.lbl_custom_path.setStyleSheet("color: #0f172a; font-weight: 500;")

    def append_log(self, text: str):
        self.log_view.appendPlainText(text)
        self.log_view.verticalScrollBar().setValue(
            self.log_view.verticalScrollBar().maximum()
        )

    def set_ui_busy(self, busy: bool):
        self.btn_start.setEnabled(not busy)
        self.btn_select_files.setEnabled(not busy)
        self.btn_clear_files.setEnabled(not busy)
        self.btn_browse_dir.setEnabled(not busy and self.radio_custom_dir.isChecked())
        self.radio_same_dir.setEnabled(not busy)
        self.radio_custom_dir.setEnabled(not busy)
        self.combo_engine.setEnabled(not busy)
        self.combo_orient.setEnabled(not busy)
        self.combo_scale.setEnabled(not busy)
        self.chk_fit_wide.setEnabled(not busy)
        self.chk_nowrap.setEnabled(not busy)
        self.chk_gridlines.setEnabled(not busy)
        self.chk_hidden.setEnabled(not busy)
        self.drop_area.setEnabled(not busy)

    def start_conversion(self):
        if not self.files_to_convert:
            QMessageBox.warning(self, "提示", "請先拖入或選擇至少一個 Excel 檔案！")
            return

        out_dir = self.custom_output_dir if self.radio_custom_dir.isChecked() else None
        if self.radio_custom_dir.isChecked() and not out_dir:
            QMessageBox.warning(self, "提示", "您勾選了自訂輸出資料夾，但尚未選取目錄！")
            return

        engine_choice = self.combo_engine.currentData()
        if engine_choice == "com" and not ExcelConverter.is_excel_installed():
            resp = QMessageBox.question(
                self,
                "提示",
                "偵測到本機尚未安裝 Microsoft Excel，是否改用「內建獨立引擎」進行轉換？",
                QMessageBox.Yes | QMessageBox.No
            )
            if resp == QMessageBox.Yes:
                engine_choice = "builtin"
                self.combo_engine.setCurrentIndex(2)
            else:
                return

        self.set_ui_busy(True)
        self.progress_bar.setValue(0)
        self.append_log("=" * 45)
        self.append_log(f"開始轉換作業，共有 {len(self.files_to_convert)} 個檔案...")

        orient_choice = self.combo_orient.currentData()
        scale_choice = float(self.combo_scale.currentData())

        self.worker = ConvertWorker(
            file_paths=list(self.files_to_convert),
            output_dir=out_dir,
            include_hidden=self.chk_hidden.isChecked(),
            engine=engine_choice,
            orientation=orient_choice,
            fit_to_page_wide=self.chk_fit_wide.isChecked(),
            no_wrap=self.chk_nowrap.isChecked(),
            font_scale=scale_choice,
            show_gridlines=self.chk_gridlines.isChecked()
        )
        self.worker.signals.progress.connect(self.on_worker_progress)
        self.worker.signals.finished.connect(self.on_worker_finished)
        self.worker.signals.error.connect(self.on_worker_error)
        self.worker.start()

    def on_worker_progress(self, info: dict):
        event_type = info.get("type")
        if event_type == "batch_file_started":
            self.append_log(f"\n▶ 正在開啟檔案 [{info['file_idx']}/{info['total_files']}]: {os.path.basename(info['file'])}")
        elif event_type == "file_started":
            self.append_log(f"  使用引擎：{info.get('engine', '預設')}")
            self.append_log(f"  工作表總數：{info['total_sheets']} 個")
        elif event_type == "sheet_started":
            curr = info["current"]
            total = info["total"]
            percent = int((curr / total) * 100)
            self.progress_bar.setValue(percent)
            self.append_log(f"  [{curr}/{total}] 匯出工作表: \"{info['sheet_name']}\" -> {info['pdf_name']}")
        elif event_type == "warning":
            self.append_log(f"  ⚠️ {info['message']}")

    def on_worker_finished(self, generated_pdfs: List[str]):
        self.progress_bar.setValue(100)
        self.set_ui_busy(False)
        self.append_log("\n" + "=" * 45)
        self.append_log(f"🎉 轉換完成！總共產出 {len(generated_pdfs)} 個 PDF 檔案。")

        if self.chk_auto_open.isChecked() and generated_pdfs:
            first_folder = os.path.dirname(generated_pdfs[0])
            try:
                os.startfile(first_folder)
            except Exception:
                pass

        QMessageBox.information(
            self,
            "轉檔完成",
            f"所有工作表已成功轉換完畢！\n共生成 {len(generated_pdfs)} 個 PDF 檔案。"
        )

    def on_worker_error(self, err_msg: str):
        self.set_ui_busy(False)
        self.append_log(f"\n❌ 轉換過程中發生錯誤: {err_msg}")
        QMessageBox.critical(self, "錯誤", f"轉檔時發生錯誤：\n{err_msg}")

def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
