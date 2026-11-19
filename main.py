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
    QComboBox, QLineEdit, QTabWidget, QMessageBox, QSpinBox
)

from pdf_tools import PDFMasterTools

class WorkerSignals(QObject):
    progress = Signal(dict)
    finished = Signal(list)
    error = Signal(str)

class GeneralWorker(QThread):
    def __init__(self, task_type: str, params: dict):
        super().__init__()
        self.task_type = task_type
        self.params = params
        self.signals = WorkerSignals()

    def run(self):
        try:
            def on_progress(info):
                self.signals.progress.emit(info)

            results = []
            tt = self.task_type

            # 1. Office 轉 PDF (Excel / Word / PPT)
            if tt == "office_to_pdf":
                file_paths = self.params["files"]
                for f_idx, fp in enumerate(file_paths, start=1):
                    ext = Path(fp).suffix.lower()
                    out_dir = self.params.get("output_dir") or os.path.dirname(os.path.abspath(fp))

                    if ext in [".xlsx", ".xls", ".xlsm"]:
                        self.signals.progress.emit({"type": "info", "message": f"正在處理 Excel [{f_idx}/{len(file_paths)}]: {os.path.basename(fp)}"})
                        pdfs = PDFMasterTools.excel_to_pdf(
                            excel_path=fp,
                            output_dir=out_dir,
                            orientation=self.params.get("orientation", "auto"),
                            fit_to_page_wide=self.params.get("fit_to_page_wide", True),
                            no_wrap=self.params.get("no_wrap", True),
                            font_scale=self.params.get("font_scale", 1.0),
                            show_gridlines=self.params.get("show_gridlines", True),
                            progress_cb=on_progress
                        )
                        results.extend(pdfs)
                    elif ext in [".docx", ".doc"]:
                        self.signals.progress.emit({"type": "info", "message": f"正在轉換 Word [{f_idx}/{len(file_paths)}]: {os.path.basename(fp)}"})
                        pdf = PDFMasterTools.word_to_pdf(fp, progress_cb=on_progress)
                        results.append(pdf)
                    elif ext in [".pptx", ".ppt"]:
                        self.signals.progress.emit({"type": "info", "message": f"正在轉換 PowerPoint [{f_idx}/{len(file_paths)}]: {os.path.basename(fp)}"})
                        pdf = PDFMasterTools.ppt_to_pdf(fp, progress_cb=on_progress)
                        results.append(pdf)

            # 2. 圖片轉 PDF (JPG/PNG to PDF)
            elif tt == "images_to_pdf":
                files = self.params["files"]
                out_file = self.params["output_file"]
                self.signals.progress.emit({"type": "info", "message": f"正在將 {len(files)} 張圖片合併為 PDF..."})
                res_pdf = PDFMasterTools.images_to_pdf(files, out_file, progress_cb=on_progress)
                results.append(res_pdf)

            # 3. PDF 合併
            elif tt == "merge_pdf":
                files = self.params["files"]
                out_file = self.params["output_file"]
                self.signals.progress.emit({"type": "info", "message": f"正在合併 {len(files)} 個 PDF 檔案..."})
                merged = PDFMasterTools.merge_pdfs(files, out_file, progress_cb=on_progress)
                results.append(merged)

            # 4. PDF 分割
            elif tt == "split_pdf":
                files = self.params["files"]
                mode = self.params.get("mode", "all_pages")
                page_range = self.params.get("range", "")
                for fp in files:
                    out_dir = self.params.get("output_dir") or os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_split")
                    self.signals.progress.emit({"type": "info", "message": f"正在分割: {os.path.basename(fp)}..."})
                    sp_files = PDFMasterTools.split_pdf(fp, out_dir, mode=mode, page_range=page_range, progress_cb=on_progress)
                    results.extend(sp_files)

            # 5. PDF 轉 Word
            elif tt == "pdf_to_word":
                files = self.params["files"]
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target_docx = os.path.join(out_dir, f"{Path(fp).stem}.docx") if out_dir else None
                    doc = PDFMasterTools.pdf_to_word(fp, target_docx, progress_cb=on_progress)
                    results.append(doc)

            # 6. PDF 轉 圖片
            elif tt == "pdf_to_images":
                files = self.params["files"]
                dpi = self.params.get("dpi", 200)
                fmt = self.params.get("format", "png")
                for fp in files:
                    target_dir = self.params.get("output_dir") or os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_images")
                    imgs = PDFMasterTools.pdf_to_images(fp, target_dir, img_format=fmt, dpi=dpi, progress_cb=on_progress)
                    results.extend(imgs)

            # 7. 旋轉 PDF
            elif tt == "rotate_pdf":
                files = self.params["files"]
                angle = self.params.get("angle", 90)
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target = os.path.join(out_dir, f"{Path(fp).stem}_rotated.pdf") if out_dir else os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_rotated.pdf")
                    r_pdf = PDFMasterTools.rotate_pdf(fp, target, angle=angle, progress_cb=on_progress)
                    results.append(r_pdf)

            # 8. 加入頁碼
            elif tt == "page_numbers":
                files = self.params["files"]
                style = self.params.get("style", "number_total")
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target = os.path.join(out_dir, f"{Path(fp).stem}_numbered.pdf") if out_dir else os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_numbered.pdf")
                    num_pdf = PDFMasterTools.add_page_numbers(fp, target, style=style, progress_cb=on_progress)
                    results.append(num_pdf)

            # 9. PDF 壓縮
            elif tt == "compress_pdf":
                files = self.params["files"]
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target = os.path.join(out_dir, f"{Path(fp).stem}_compressed.pdf") if out_dir else os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_compressed.pdf")
                    comp_pdf = PDFMasterTools.compress_pdf(fp, target, progress_cb=on_progress)
                    results.append(comp_pdf)

            # 10. 浮水印
            elif tt == "watermark":
                files = self.params["files"]
                wm_text = self.params.get("text", "CONFIDENTIAL")
                opacity = self.params.get("opacity", 0.25)
                rotation = self.params.get("rotation", 45)
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target = os.path.join(out_dir, f"{Path(fp).stem}_watermarked.pdf") if out_dir else os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_watermarked.pdf")
                    w_file = PDFMasterTools.add_watermark(fp, target, text=wm_text, opacity=opacity, rotation=rotation, progress_cb=on_progress)
                    results.append(w_file)

            # 11. 加密保護
            elif tt == "protect":
                files = self.params["files"]
                pwd = self.params.get("password", "")
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target = os.path.join(out_dir, f"{Path(fp).stem}_protected.pdf") if out_dir else os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_protected.pdf")
                    p_file = PDFMasterTools.protect_pdf(fp, target, password=pwd, progress_cb=on_progress)
                    results.append(p_file)

            # 12. 解除密碼
            elif tt == "unlock":
                files = self.params["files"]
                pwd = self.params.get("password", "")
                out_dir = self.params.get("output_dir")
                for fp in files:
                    target = os.path.join(out_dir, f"{Path(fp).stem}_unlocked.pdf") if out_dir else os.path.join(os.path.dirname(fp), f"{Path(fp).stem}_unlocked.pdf")
                    u_file = PDFMasterTools.unlock_pdf(fp, target, password=pwd, progress_cb=on_progress)
                    results.append(u_file)

            self.signals.finished.emit(results)
        except Exception as e:
            self.signals.error.emit(str(e))

class DropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self, accepted_exts: List[str], hint_text: str = "將檔案拖曳至此處", parent=None):
        super().__init__(parent)
        self.accepted_exts = [e.lower() for e in accepted_exts]
        self.setAcceptDrops(True)
        self.setObjectName("dropZone")

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(3)

        self.lbl_icon = QLabel("📥", self)
        self.lbl_icon.setStyleSheet("font-size: 32px;")
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_icon)

        self.lbl_text = QLabel(hint_text, self)
        self.lbl_text.setAlignment(Qt.AlignCenter)
        self.lbl_text.setStyleSheet("color: #1e293b; font-size: 13px; font-weight: 600;")
        layout.addWidget(self.lbl_text)

        ext_label = "支援格式: " + " / ".join(self.accepted_exts)
        self.lbl_sub = QLabel(ext_label, self)
        self.lbl_sub.setAlignment(Qt.AlignCenter)
        self.lbl_sub.setStyleSheet("color: #64748b; font-size: 11px;")
        layout.addWidget(self.lbl_sub)
        self.reset_style()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                fn = url.toLocalFile().lower()
                if any(fn.endswith(ext) for ext in self.accepted_exts):
                    event.acceptProposedAction()
                    self.setStyleSheet("""
                        #dropZone {
                            border: 2px dashed #2563eb;
                            border-radius: 10px;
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
            p = url.toLocalFile()
            if any(p.lower().endswith(ext) for ext in self.accepted_exts) and os.path.isfile(p):
                files.append(p)
        if files:
            self.files_dropped.emit(files)

    def reset_style(self):
        self.setStyleSheet("""
            #dropZone {
                border: 2px dashed #cbd5e1;
                border-radius: 10px;
                background-color: #f8fafc;
            }
            #dropZone:hover {
                border: 2px dashed #3b82f6;
                background-color: #f1f5f9;
            }
        """)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF 全能大師 (PDF Master Toolbox) - 本機離線安全版")
        self.resize(920, 840)
        self.worker: Optional[GeneralWorker] = None

        self.setup_ui()
        self.apply_styles()

    def setup_ui(self):
        central = QWidget(self)
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(18, 16, 18, 16)
        root_layout.setSpacing(10)

        # 頂部 Header
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        lbl_app = QLabel("PDF 全能大師 (PDF Master Toolbox)", self)
        lbl_app.setObjectName("appTitle")
        lbl_desc = QLabel("本機離線安全版・整合 iLovePDF 最強高頻工具・100% 機密零上傳", self)
        lbl_desc.setObjectName("appSubtitle")
        title_box.addWidget(lbl_app)
        title_box.addWidget(lbl_desc)
        header.addLayout(title_box)
        header.addStretch()

        btn_about = QPushButton("ℹ️ 關於與簽章資訊", self)
        btn_about.clicked.connect(self.show_about)
        header.addWidget(btn_about)
        root_layout.addLayout(header)

        # 核心分頁導航 (Tabs)
        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("mainTabs")

        # 建立功能頁面
        self.tab_office = self.create_office_tab()
        self.tab_img2pdf = self.create_img2pdf_tab()
        self.tab_merge = self.create_merge_tab()
        self.tab_split = self.create_split_tab()
        self.tab_word = self.create_word_tab()
        self.tab_images = self.create_images_tab()
        self.tab_optimize = self.create_optimize_tab()
        self.tab_security = self.create_security_tab()

        self.tabs.addTab(self.tab_office, "📊 Office 轉 PDF")
        self.tabs.addTab(self.tab_img2pdf, "📷 圖片轉 PDF")
        self.tabs.addTab(self.tab_merge, "🔗 PDF 合併")
        self.tabs.addTab(self.tab_split, "✂️ PDF 分割 / 提取")
        self.tabs.addTab(self.tab_word, "📝 PDF 轉 Word")
        self.tabs.addTab(self.tab_images, "🖼️ PDF 轉 圖片")
        self.tabs.addTab(self.tab_optimize, "⚡ 旋轉 / 頁碼 / 壓縮")
        self.tabs.addTab(self.tab_security, "🔒 浮水印 & 安全加密")

        root_layout.addWidget(self.tabs)

        # 底部共用進度條與紀錄框
        lbl_log = QLabel("操作日誌與處理狀態：", self)
        lbl_log.setStyleSheet("font-weight: 600; color: #475569; font-size: 12px;")
        root_layout.addWidget(lbl_log)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(14)
        root_layout.addWidget(self.progress_bar)

        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setObjectName("logView")
        self.log_view.setFixedHeight(115)
        self.log_view.setPlaceholderText("所有工具之轉換紀錄與即時進度將顯示於此...")
        root_layout.addWidget(self.log_view)

    # ------------------ Tab 1: Office 轉 PDF (Excel / Word / PPT) ------------------
    def create_office_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_office = DropZone([".xlsx", ".xls", ".xlsm", ".docx", ".doc", ".pptx", ".ppt"], "拖曳 Excel / Word / PowerPoint 檔案至此處")
        self.dz_office.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_office))
        lay.addWidget(self.dz_office)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 Office 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.xlsx *.xls *.xlsm *.docx *.doc *.pptx *.ppt"], self.list_office))
        b_clear = QPushButton("🗑️ 清空清單", w)
        b_clear.clicked.connect(lambda: self.list_office.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_office = QListWidget(w)
        self.list_office.setFixedHeight(75)
        lay.addWidget(self.list_office)

        opt_frame = QFrame(w)
        opt_frame.setObjectName("subFrame")
        opt_lay = QHBoxLayout(opt_frame)

        self.cb_excel_orient = QComboBox(opt_frame)
        self.cb_excel_orient.addItem("Excel 紙張：自動 (寬表格橫向)", "auto")
        self.cb_excel_orient.addItem("Excel 紙張：強制橫向", "landscape")
        self.cb_excel_orient.addItem("Excel 紙張：強制直向", "portrait")

        self.cb_excel_scale = QComboBox(opt_frame)
        self.cb_excel_scale.addItem("Excel 字體：標準最適 (100%)", 1.0)
        self.cb_excel_scale.addItem("Excel 字體：較大 (120%)", 1.2)
        self.cb_excel_scale.addItem("Excel 字體：特大 (140%)", 1.4)
        self.cb_excel_scale.addItem("Excel 字體：緊湊 (85%)", 0.85)

        self.chk_excel_wide = QCheckBox("符合 1 頁寬", opt_frame)
        self.chk_excel_wide.setChecked(True)
        self.chk_excel_grid = QCheckBox("保留格線", opt_frame)
        self.chk_excel_grid.setChecked(True)

        opt_lay.addWidget(self.cb_excel_orient)
        opt_lay.addWidget(self.cb_excel_scale)
        opt_lay.addWidget(self.chk_excel_wide)
        opt_lay.addWidget(self.chk_excel_grid)
        lay.addWidget(opt_frame)

        btn_run = QPushButton("🚀 開始將 Office 檔案轉為 PDF (零跑版)", w)
        btn_run.setObjectName("actionBtn")
        btn_run.clicked.connect(self.run_office_convert)
        lay.addWidget(btn_run)
        return w

    # ------------------ Tab 2: 圖片轉 PDF (JPG/PNG to PDF) ------------------
    def create_img2pdf_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_img2pdf = DropZone([".jpg", ".jpeg", ".png", ".bmp", ".webp"], "將手機拍照或掃描的多張圖片拖曳至此處")
        self.dz_img2pdf.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_img2pdf))
        lay.addWidget(self.dz_img2pdf)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇圖片...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.jpg *.jpeg *.png *.bmp *.webp"], self.list_img2pdf))
        b_up = QPushButton("⬆️ 上移", w)
        b_up.clicked.connect(lambda: self.move_list_item(self.list_img2pdf, -1))
        b_down = QPushButton("⬇️ 下移", w)
        b_down.clicked.connect(lambda: self.move_list_item(self.list_img2pdf, 1))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_img2pdf.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_up)
        btn_row.addWidget(b_down)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_img2pdf = QListWidget(w)
        self.list_img2pdf.setFixedHeight(85)
        lay.addWidget(self.list_img2pdf)

        lbl_tip = QLabel("💡 提示：圖片將依清單順序逐頁拼接，您可透過上移/下移自由調整頁碼順序！", w)
        lbl_tip.setStyleSheet("color: #0369a1; font-size: 11px;")
        lay.addWidget(lbl_tip)

        btn_run = QPushButton("📷 將圖片按順序合併為一份 PDF 文件", w)
        btn_run.setObjectName("actionBtn")
        btn_run.clicked.connect(self.run_img2pdf)
        lay.addWidget(btn_run)
        return w

    # ------------------ Tab 3: PDF 合併 ------------------
    def create_merge_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_merge = DropZone([".pdf"], "將多個 PDF 檔案拖曳至此處進行合併")
        self.dz_merge.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_merge))
        lay.addWidget(self.dz_merge)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 PDF 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.pdf"], self.list_merge))
        b_up = QPushButton("⬆️ 上移", w)
        b_up.clicked.connect(lambda: self.move_list_item(self.list_merge, -1))
        b_down = QPushButton("⬇️ 下移", w)
        b_down.clicked.connect(lambda: self.move_list_item(self.list_merge, 1))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_merge.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_up)
        btn_row.addWidget(b_down)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_merge = QListWidget(w)
        self.list_merge.setFixedHeight(85)
        lay.addWidget(self.list_merge)

        btn_run = QPushButton("🔗 將清單中的 PDF 合併為單一檔案", w)
        btn_run.setObjectName("actionBtn")
        btn_run.clicked.connect(self.run_merge)
        lay.addWidget(btn_run)
        return w

    # ------------------ Tab 4: PDF 分割 ------------------
    def create_split_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_split = DropZone([".pdf"], "拖曳欲分割之 PDF 檔案至此處")
        self.dz_split.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_split))
        lay.addWidget(self.dz_split)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 PDF 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.pdf"], self.list_split))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_split.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_split = QListWidget(w)
        self.list_split.setFixedHeight(75)
        lay.addWidget(self.list_split)

        opt_frame = QFrame(w)
        opt_frame.setObjectName("subFrame")
        opt_lay = QHBoxLayout(opt_frame)

        self.rb_split_all = QRadioButton("每 1 頁拆成獨立 PDF", opt_frame)
        self.rb_split_all.setChecked(True)
        self.rb_split_range = QRadioButton("指定頁碼範圍：", opt_frame)
        self.edit_page_range = QLineEdit(opt_frame)
        self.edit_page_range.setPlaceholderText("例如: 1-3, 5, 8-10")
        self.edit_page_range.setEnabled(False)
        self.rb_split_range.toggled.connect(self.edit_page_range.setEnabled)

        opt_lay.addWidget(self.rb_split_all)
        opt_lay.addWidget(self.rb_split_range)
        opt_lay.addWidget(self.edit_page_range)
        lay.addWidget(opt_frame)

        btn_run = QPushButton("✂️ 開始分割 / 提取頁面", w)
        btn_run.setObjectName("actionBtn")
        btn_run.clicked.connect(self.run_split)
        lay.addWidget(btn_run)
        return w

    # ------------------ Tab 5: PDF 轉 Word ------------------
    def create_word_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_word = DropZone([".pdf"], "拖曳 PDF 檔案以轉換為 Word (.docx) 文件")
        self.dz_word.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_word))
        lay.addWidget(self.dz_word)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 PDF 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.pdf"], self.list_word))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_word.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_word = QListWidget(w)
        self.list_word.setFixedHeight(85)
        lay.addWidget(self.list_word)

        lbl_tip = QLabel("💡 提示：本機離線版面還原技術，保留表格邊框、段落結構、字型樣式與圖片，不經外部伺服器！", w)
        lbl_tip.setStyleSheet("color: #0369a1; font-size: 11px;")
        lay.addWidget(lbl_tip)

        btn_run = QPushButton("📝 開始轉換為 Word 文件 (.docx)", w)
        btn_run.setObjectName("actionBtn")
        btn_run.clicked.connect(self.run_pdf_to_word)
        lay.addWidget(btn_run)
        return w

    # ------------------ Tab 6: PDF 轉 圖片 ------------------
    def create_images_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_imgs = DropZone([".pdf"], "拖曳 PDF 檔案以批次轉為高解析度圖片")
        self.dz_imgs.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_imgs))
        lay.addWidget(self.dz_imgs)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 PDF 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.pdf"], self.list_imgs))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_imgs.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_imgs = QListWidget(w)
        self.list_imgs.setFixedHeight(75)
        lay.addWidget(self.list_imgs)

        opt_frame = QFrame(w)
        opt_frame.setObjectName("subFrame")
        opt_lay = QHBoxLayout(opt_frame)

        lbl_fmt = QLabel("圖片格式：", opt_frame)
        self.cb_img_fmt = QComboBox(opt_frame)
        self.cb_img_fmt.addItem("PNG (高無損透明)", "png")
        self.cb_img_fmt.addItem("JPG (標準照片)", "jpg")

        lbl_dpi = QLabel("解析度 (DPI)：", opt_frame)
        self.cb_img_dpi = QComboBox(opt_frame)
        self.cb_img_dpi.addItem("200 DPI (清晰標準)", 200)
        self.cb_img_dpi.addItem("300 DPI (超高清印刷級)", 300)
        self.cb_img_dpi.addItem("150 DPI (輕量預覽)", 150)

        opt_lay.addWidget(lbl_fmt)
        opt_lay.addWidget(self.cb_img_fmt)
        opt_lay.addSpacing(12)
        opt_lay.addWidget(lbl_dpi)
        opt_lay.addWidget(self.cb_img_dpi)
        opt_lay.addStretch()
        lay.addWidget(opt_frame)

        btn_run = QPushButton("🖼️ 開始逐頁匯出為圖片", w)
        btn_run.setObjectName("actionBtn")
        btn_run.clicked.connect(self.run_pdf_to_images)
        lay.addWidget(btn_run)
        return w

    # ------------------ Tab 7: 排版與壓縮 (旋轉 / 頁碼 / 壓縮) ------------------
    def create_optimize_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_opt = DropZone([".pdf"], "拖曳 PDF 檔案以進行旋轉、加入頁碼或瘦身壓縮")
        self.dz_opt.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_opt))
        lay.addWidget(self.dz_opt)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 PDF 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.pdf"], self.list_opt))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_opt.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_opt = QListWidget(w)
        self.list_opt.setFixedHeight(75)
        lay.addWidget(self.list_opt)

        # 旋轉卡片
        rot_box = QFrame(w)
        rot_box.setObjectName("subFrame")
        rot_lay = QHBoxLayout(rot_box)
        lbl_rot = QLabel("旋轉方向：", rot_box)
        self.cb_rot_angle = QComboBox(rot_box)
        self.cb_rot_angle.addItem("向右順時針旋轉 90°", 90)
        self.cb_rot_angle.addItem("向左逆時針旋轉 90°", 270)
        self.cb_rot_angle.addItem("顛倒旋轉 180°", 180)
        btn_run_rot = QPushButton("🔄 旋轉頁面", rot_box)
        btn_run_rot.clicked.connect(self.run_rotate)
        rot_lay.addWidget(lbl_rot)
        rot_lay.addWidget(self.cb_rot_angle)
        rot_lay.addWidget(btn_run_rot)
        lay.addWidget(rot_box)

        # 頁碼卡片
        num_box = QFrame(w)
        num_box.setObjectName("subFrame")
        num_lay = QHBoxLayout(num_box)
        lbl_num = QLabel("頁碼樣式：", num_box)
        self.cb_num_style = QComboBox(num_box)
        self.cb_num_style.addItem("底部置中：1 / 10", "number_total")
        self.cb_num_style.addItem("底部置中：第 1 頁", "simple")
        btn_run_num = QPushButton("🔢 加入頁碼", num_box)
        btn_run_num.clicked.connect(self.run_add_page_numbers)
        num_lay.addWidget(lbl_num)
        num_lay.addWidget(self.cb_num_style)
        num_lay.addWidget(btn_run_num)
        lay.addWidget(num_box)

        # 壓縮卡片
        comp_box = QFrame(w)
        comp_box.setObjectName("subFrame")
        comp_lay = QHBoxLayout(comp_box)
        lbl_comp = QLabel("文件壓縮：清理無效物件流與高解析度圖層", comp_box)
        lbl_comp.setStyleSheet("color: #475569;")
        btn_run_comp = QPushButton("🗜️ 深度壓縮 PDF", comp_box)
        btn_run_comp.clicked.connect(self.run_compress)
        comp_lay.addWidget(lbl_comp)
        comp_lay.addStretch()
        comp_lay.addWidget(btn_run_comp)
        lay.addWidget(comp_box)

        return w

    # ------------------ Tab 8: 浮水印與加密 ------------------
    def create_security_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)

        self.dz_sec = DropZone([".pdf"], "拖曳 PDF 檔案以加入浮水印或進行密碼保護")
        self.dz_sec.files_dropped.connect(lambda fs: self.add_files_to_list(fs, self.list_sec))
        lay.addWidget(self.dz_sec)

        btn_row = QHBoxLayout()
        b_add = QPushButton("📁 選擇 PDF 檔案...", w)
        b_add.clicked.connect(lambda: self.browse_files(["*.pdf"], self.list_sec))
        b_clear = QPushButton("🗑️ 清空", w)
        b_clear.clicked.connect(lambda: self.list_sec.clear())
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_clear)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.list_sec = QListWidget(w)
        self.list_sec.setFixedHeight(75)
        lay.addWidget(self.list_sec)

        wm_box = QFrame(w)
        wm_box.setObjectName("subFrame")
        wm_lay = QHBoxLayout(wm_box)
        lbl_wm = QLabel("浮水印文字：", wm_box)
        self.edit_wm_text = QLineEdit(wm_box)
        self.edit_wm_text.setText("機密文件 CONFIDENTIAL")
        btn_add_wm = QPushButton("💧 加入浮水印", wm_box)
        btn_add_wm.clicked.connect(self.run_watermark)
        wm_lay.addWidget(lbl_wm)
        wm_lay.addWidget(self.edit_wm_text)
        wm_lay.addWidget(btn_add_wm)
        lay.addWidget(wm_box)

        pwd_box = QFrame(w)
        pwd_box.setObjectName("subFrame")
        pwd_lay = QHBoxLayout(pwd_box)
        lbl_pwd = QLabel("PDF 密碼：", pwd_box)
        self.edit_pwd = QLineEdit(pwd_box)
        self.edit_pwd.setEchoMode(QLineEdit.Password)
        self.edit_pwd.setPlaceholderText("請輸入密碼...")
        btn_protect = QPushButton("🔒 加密保護", pwd_box)
        btn_protect.clicked.connect(self.run_protect)
        btn_unlock = QPushButton("🔓 解除密碼", pwd_box)
        btn_unlock.clicked.connect(self.run_unlock)

        pwd_lay.addWidget(lbl_pwd)
        pwd_lay.addWidget(self.edit_pwd)
        pwd_lay.addWidget(btn_protect)
        pwd_lay.addWidget(btn_unlock)
        lay.addWidget(pwd_box)

        return w

    # ------------------ 工具輔助函數 ------------------
    def add_files_to_list(self, files: List[str], target_list: QListWidget):
        for f in files:
            existing = [target_list.item(i).text() for i in range(target_list.count())]
            if f not in existing:
                target_list.addItem(f)
        self.append_log(f"已加入 {len(files)} 個檔案至處理清單")

    def browse_files(self, filter_patterns: List[str], target_list: QListWidget):
        pattern_str = ";;".join([f"支援檔案 ({p})" for p in filter_patterns]) + ";;所有檔案 (*.*)"
        files, _ = QFileDialog.getOpenFileNames(self, "選擇檔案", "", pattern_str)
        if files:
            self.add_files_to_list(files, target_list)

    def move_list_item(self, list_widget: QListWidget, direction: int):
        curr_row = list_widget.currentRow()
        if curr_row < 0:
            return
        new_row = curr_row + direction
        if 0 <= new_row < list_widget.count():
            item = list_widget.takeItem(curr_row)
            list_widget.insertItem(new_row, item)
            list_widget.setCurrentRow(new_row)

    def get_list_items(self, list_widget: QListWidget) -> List[str]:
        return [list_widget.item(i).text() for i in range(list_widget.count())]

    def append_log(self, text: str):
        self.log_view.appendPlainText(text)
        self.log_view.verticalScrollBar().setValue(self.log_view.verticalScrollBar().maximum())

    def start_worker(self, task_type: str, params: dict):
        self.progress_bar.setValue(0)
        self.append_log("=" * 50)
        self.append_log(f"▶ 啟動任務：{task_type}...")

        self.worker = GeneralWorker(task_type, params)
        self.worker.signals.progress.connect(self.on_worker_progress)
        self.worker.signals.finished.connect(self.on_worker_finished)
        self.worker.signals.error.connect(self.on_worker_error)
        self.worker.start()

    def on_worker_progress(self, info: dict):
        t = info.get("type")
        if t == "info":
            self.append_log(info.get("message", ""))
        elif "current" in info and "total" in info:
            pct = int((info["current"] / info["total"]) * 100)
            self.progress_bar.setValue(pct)
            if "file" in info:
                self.append_log(f"  處理進度: [{info['current']}/{info['total']}] {info['file']}")

    def on_worker_finished(self, results: List[str]):
        self.progress_bar.setValue(100)
        self.append_log("\n" + "=" * 50)
        self.append_log(f"🎉 任務處理完成！共產生 {len(results)} 個輸出項目。")
        for r in results[:5]:
            self.append_log(f"  ✔ {r}")
        if len(results) > 5:
            self.append_log(f"  ... 以及其他 {len(results) - 5} 個檔案。")

        if results and os.path.exists(results[0]):
            try:
                os.startfile(os.path.dirname(results[0]))
            except Exception:
                pass

        QMessageBox.information(self, "處理完成", f"操作已成功完成！\n共產出 {len(results)} 個項目。")

    def on_worker_error(self, err_msg: str):
        self.append_log(f"\n❌ 發生錯誤: {err_msg}")
        QMessageBox.critical(self, "錯誤", f"處理過程中發生錯誤：\n{err_msg}")

    # ------------------ 任務觸發 Action ------------------
    def run_office_convert(self):
        files = self.get_list_items(self.list_office)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入或選擇至少一個 Office 檔案 (Excel/Word/PPT)！")
            return
        params = {
            "files": files,
            "orientation": self.cb_excel_orient.currentData(),
            "fit_to_page_wide": self.chk_excel_wide.isChecked(),
            "no_wrap": True,
            "font_scale": float(self.cb_excel_scale.currentData()),
            "show_gridlines": self.chk_excel_grid.isChecked()
        }
        self.start_worker("office_to_pdf", params)

    def run_img2pdf(self):
        files = self.get_list_items(self.list_img2pdf)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入至少一張欲合併的圖片！")
            return
        save_file, _ = QFileDialog.getSaveFileName(self, "儲存圖片合併之 PDF", "images_combined.pdf", "PDF 文件 (*.pdf)")
        if save_file:
            self.start_worker("images_to_pdf", {"files": files, "output_file": save_file})

    def run_merge(self):
        files = self.get_list_items(self.list_merge)
        if len(files) < 2:
            QMessageBox.warning(self, "提示", "PDF 合併功能需要至少 2 個 PDF 檔案！")
            return
        save_file, _ = QFileDialog.getSaveFileName(self, "儲存合併之 PDF", "merged.pdf", "PDF 文件 (*.pdf)")
        if save_file:
            self.start_worker("merge_pdf", {"files": files, "output_file": save_file})

    def run_split(self):
        files = self.get_list_items(self.list_split)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入或選擇欲分割的 PDF 檔案！")
            return
        mode = "all_pages" if self.rb_split_all.isChecked() else "range"
        rng = self.edit_page_range.text().strip()
        if mode == "range" and not rng:
            QMessageBox.warning(self, "提示", "請輸入欲提取的頁碼範圍（例如: 1-3, 5）！")
            return
        self.start_worker("split_pdf", {"files": files, "mode": mode, "range": rng})

    def run_pdf_to_word(self):
        files = self.get_list_items(self.list_word)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲轉換為 Word 的 PDF 檔案！")
            return
        self.start_worker("pdf_to_word", {"files": files})

    def run_pdf_to_images(self):
        files = self.get_list_items(self.list_imgs)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲轉換為圖片的 PDF 檔案！")
            return
        params = {
            "files": files,
            "format": self.cb_img_fmt.currentData(),
            "dpi": int(self.cb_img_dpi.currentData())
        }
        self.start_worker("pdf_to_images", params)

    def run_rotate(self):
        files = self.get_list_items(self.list_opt)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲旋轉的 PDF 檔案！")
            return
        angle = int(self.cb_rot_angle.currentData())
        self.start_worker("rotate_pdf", {"files": files, "angle": angle})

    def run_add_page_numbers(self):
        files = self.get_list_items(self.list_opt)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲加入頁碼的 PDF 檔案！")
            return
        style = self.cb_num_style.currentData()
        self.start_worker("page_numbers", {"files": files, "style": style})

    def run_compress(self):
        files = self.get_list_items(self.list_opt)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲壓縮瘦身的 PDF 檔案！")
            return
        self.start_worker("compress_pdf", {"files": files})

    def run_watermark(self):
        files = self.get_list_items(self.list_sec)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲加入浮水印的 PDF 檔案！")
            return
        txt = self.edit_wm_text.text().strip()
        if not txt:
            QMessageBox.warning(self, "提示", "請輸入浮水印文字！")
            return
        self.start_worker("watermark", {"files": files, "text": txt})

    def run_protect(self):
        files = self.get_list_items(self.list_sec)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲加密保護的 PDF 檔案！")
            return
        pwd = self.edit_pwd.text().strip()
        if not pwd:
            QMessageBox.warning(self, "提示", "請輸入加密保護密碼！")
            return
        self.start_worker("protect", {"files": files, "password": pwd})

    def run_unlock(self):
        files = self.get_list_items(self.list_sec)
        if not files:
            QMessageBox.warning(self, "提示", "請先拖入欲解鎖的 PDF 檔案！")
            return
        pwd = self.edit_pwd.text().strip()
        if not pwd:
            QMessageBox.warning(self, "提示", "請輸入該 PDF 既有之開啟密碼以進行解鎖！")
            return
        self.start_worker("unlock", {"files": files, "password": pwd})

    def show_about(self):
        QMessageBox.about(
            self,
            "關於 PDF 全能大師",
            "<h3>PDF 全能大師 (PDF Master Toolbox)</h3>"
            "<p><b>版本:</b> v3.0 旗艦旗艦版 (本機離線安全版)</p>"
            "<p><b>全能工具箱特色:</b>"
            "<ul>"
            "<li>📊 Office 轉 PDF：支援 Excel (多工作表獨立大字滿版)、Word、PPT 原生零跑版轉換。</li>"
            "<li>📷 圖片轉 PDF：多張照片手機掃描檔一鍵拼接成單一 PDF。</li>"
            "<li>🔗 PDF 合併：自由排序、極速拼接。</li>"
            "<li>✂️ PDF 分割：每頁拆分或指定頁碼提取。</li>"
            "<li>📝 PDF 轉 Word：神經網絡排版還原。</li>"
            "<li>🖼️ PDF 轉圖片：200/300 DPI 超高清晰度。</li>"
            "<li>⚡ 旋轉/頁碼/壓縮：任意角度旋轉、置中頁碼、深度瘦身壓縮。</li>"
            "<li>🔒 安全與浮水印：半透明浮水印、AES-128 加解密。</li>"
            "<li>🛡️ 數位簽章：含 Microsoft Authenticode 與 DigiCert 時間戳。</li>"
            "</ul></p>"
            "<p>100% 本機離線處理，機密財務與個人資料安全無虞！</p>"
        )

    def apply_styles(self):
        self.setStyleSheet("""
            QWidget {
                font-family: "Segoe UI", "Microsoft JhengHei", "PingFang TC", sans-serif;
                font-size: 13px;
                color: #0f172a;
                background-color: #f8fafc;
            }
            #appTitle {
                font-size: 20px;
                font-weight: 700;
                color: #0f172a;
            }
            #appSubtitle {
                font-size: 12px;
                color: #64748b;
            }
            #mainTabs::pane {
                border: 1px solid #cbd5e1;
                background: #ffffff;
                border-radius: 8px;
                padding: 10px;
            }
            QTabBar::tab {
                background: #f1f5f9;
                border: 1px solid #cbd5e1;
                padding: 7px 13px;
                margin-right: 3px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: 600;
                color: #475569;
                font-size: 12px;
            }
            QTabBar::tab:selected {
                background: #ffffff;
                border-bottom-color: #ffffff;
                color: #2563eb;
            }
            #subFrame {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 4px;
            }
            QListWidget {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px;
                font-size: 12px;
            }
            #logView {
                background-color: #0f172a;
                color: #f8fafc;
                border: 1px solid #334155;
                border-radius: 6px;
                font-family: "Consolas", "Courier New", monospace;
                font-size: 11px;
            }
            QPushButton {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 5px 12px;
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
            #actionBtn {
                background-color: #2563eb;
                color: #ffffff;
                font-size: 14px;
                font-weight: 600;
                border: none;
                border-radius: 6px;
                padding: 9px;
            }
            #actionBtn:hover {
                background-color: #1d4ed8;
            }
            #actionBtn:pressed {
                background-color: #1e40af;
            }
            QProgressBar {
                border: 1px solid #e2e8f0;
                border-radius: 7px;
                background-color: #e2e8f0;
                text-align: center;
                font-size: 10px;
                font-weight: bold;
                color: #1e293b;
            }
            QProgressBar::chunk {
                background-color: #3b82f6;
                border-radius: 6px;
            }
            QLineEdit, QComboBox {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 4px 8px;
            }
        """)

def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
