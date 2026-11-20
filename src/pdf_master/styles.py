"""應用程式樣式表 (QSS)。顏色系統：slate 灰階 + blue-600 主色。"""
from .widgets import write_check_icon

_QSS = """
            * {
                font-family: "Segoe UI", "Microsoft JhengHei UI", "Microsoft JhengHei", "PingFang TC", sans-serif;
                font-size: 13px;
                color: #0f172a;
            }
            #root, #stack, #page, #pageScroll, #pageScroll > QWidget > QWidget { background: #f8fafc; }
            QToolTip { background: #0f172a; color: #f8fafc; border: none; padding: 4px 8px; }

            /* ---------- 側邊欄 ---------- */
            #sidebar { background: #ffffff; border-right: 1px solid #e2e8f0; }
            #appTitle { font-size: 18px; font-weight: 700; }
            #appSubtitle { font-size: 11px; color: #64748b; }
            #nav { background: transparent; border: none; outline: 0; }
            #nav::item { padding: 0 10px; margin: 0; border-radius: 8px; color: #334155; }
            #nav::item:disabled { background: transparent; padding-top: 8px; }
            #nav::item:hover { background: #f1f5f9; }
            #nav::item:selected { background: #eff6ff; color: #1d4ed8; font-weight: 600; }

            /* ---------- 頁面標題 ---------- */
            #pageTitle { font-size: 20px; font-weight: 700; }
            #pageDesc { color: #64748b; }
            #sectionLabel { font-weight: 600; color: #334155; }
            #countLabel, #muted { color: #64748b; }
            #tip { color: #0369a1; background: #f0f9ff; border: 1px solid #bae6fd; border-radius: 8px; padding: 8px 10px; }
            #pageIcon { font-size: 30px; padding-top: 2px; }
            #optLabel { color: #475569; min-width: 90px; }

            /* ---------- 首頁 ---------- */
            #homeTitle { font-size: 24px; font-weight: 700; }
            #catLabel { font-size: 14px; font-weight: 700; color: #334155; padding-top: 6px; }
            #searchBox { border-radius: 18px; padding: 7px 14px; }
            #toolCard { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; }
            #toolCard:hover { border-color: #93c5fd; background: #f8fbff; }
            #cardIcon { font-size: 24px; background: transparent; }
            #cardName { font-size: 14px; font-weight: 700; background: transparent; }
            #cardDesc { font-size: 12px; color: #64748b; background: transparent; }

            /* ---------- 拖放區 ---------- */
            #dropZone { border: 2px dashed #cbd5e1; border-radius: 12px; background: #ffffff; }
            #dropZone:hover { border-color: #93c5fd; }
            #dropZone[active="true"] { border-color: #2563eb; background: #eff6ff; }
            #dropIcon { font-size: 28px; }
            #dropText { font-size: 14px; font-weight: 600; color: #1e293b; }
            #dropSub { font-size: 11px; color: #64748b; }

            /* ---------- 卡片 / 清單 ---------- */
            #card { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; }
            #cardTitle { font-weight: 600; color: #334155; }
            #fileList { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 4px; }
            #pageGrid { background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: 10px; padding: 6px; }
            #fileList::item { padding: 6px 8px; border-radius: 6px; }
            #fileList::item:hover { background: #f8fafc; }
            #fileList::item:selected { background: #dbeafe; color: #1e3a8a; }

            /* ---------- 按鈕 ---------- */
            QPushButton {
                background: #ffffff; border: 1px solid #cbd5e1; border-radius: 7px;
                padding: 6px 14px; color: #334155;
            }
            QPushButton:hover { background: #f1f5f9; border-color: #94a3b8; }
            QPushButton:pressed { background: #e2e8f0; }
            QPushButton:disabled { color: #94a3b8; background: #f1f5f9; border-color: #e2e8f0; }
            #primaryBtn, #primaryBtnSm {
                background: #2563eb; color: #ffffff; border: none; font-weight: 600;
            }
            #primaryBtn { font-size: 14px; padding: 11px; border-radius: 9px; }
            #primaryBtnSm { padding: 7px 18px; min-width: 72px; }
            #primaryBtn:hover, #primaryBtnSm:hover { background: #1d4ed8; }
            #primaryBtn:pressed, #primaryBtnSm:pressed { background: #1e40af; }
            #primaryBtn:disabled, #primaryBtnSm:disabled { background: #93c5fd; color: #eff6ff; }
            #linkBtn, #ghostBtn { background: transparent; border: none; color: #2563eb; padding: 4px 8px; }
            #linkBtn:hover, #ghostBtn:hover { background: #eff6ff; }
            #ghostBtn { color: #475569; text-align: left; padding: 8px 12px; }
            #dangerBtn { background: #fff1f2; border: 1px solid #fecdd3; color: #be123c; padding: 2px 12px; border-radius: 9px; font-size: 11px; }
            #dangerBtn:hover { background: #ffe4e6; }

            /* ---------- 表單元件 ---------- */
            QLineEdit, QComboBox {
                background: #ffffff; border: 1px solid #cbd5e1; border-radius: 7px;
                padding: 6px 10px; min-height: 20px;
            }
            QLineEdit:focus, QComboBox:focus { border-color: #3b82f6; }
            QLineEdit:disabled { background: #f1f5f9; color: #94a3b8; }
            QComboBox::drop-down { border: none; width: 24px; }
            QComboBox QAbstractItemView {
                background: #ffffff; border: 1px solid #cbd5e1; selection-background-color: #dbeafe;
                selection-color: #1e3a8a; outline: 0;
            }
            QCheckBox, QRadioButton { spacing: 8px; background: transparent; }
            QCheckBox::indicator, QRadioButton::indicator {
                width: 16px; height: 16px; border: 1.5px solid #94a3b8; background: #ffffff;
            }
            QCheckBox::indicator { border-radius: 4px; }
            QRadioButton::indicator { border-radius: 9px; }
            QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: #3b82f6; }
            QCheckBox::indicator:checked { background: #2563eb; border-color: #2563eb; image: url(CHECK_SVG); }
            QRadioButton::indicator:checked { border: 5px solid #2563eb; width: 8px; height: 8px; }

            /* ---------- 日誌區 ---------- */
            #logPanel { background: #f8fafc; border-top: 1px solid #e2e8f0; }
            #mainSplit::handle { background: #e2e8f0; height: 3px; }
            #mainSplit::handle:hover { background: #93c5fd; }
            #statusIdle, #statusBusy, #statusOk, #statusWarn, #statusErr {
                border-radius: 9px; padding: 1px 10px; font-size: 11px; font-weight: 600;
            }
            #statusIdle { background: #e2e8f0; color: #475569; }
            #statusBusy { background: #dbeafe; color: #1d4ed8; }
            #statusOk   { background: #dcfce7; color: #15803d; }
            #statusWarn { background: #fef3c7; color: #b45309; }
            #statusErr  { background: #fee2e2; color: #b91c1c; }
            QProgressBar { border: none; border-radius: 4px; background: #e2e8f0; }
            QProgressBar::chunk { background: #3b82f6; border-radius: 4px; }
            #logView {
                background: #0f172a; color: #e2e8f0; border: none; border-radius: 8px; padding: 6px;
                font-family: "Cascadia Mono", "Consolas", "Microsoft JhengHei", monospace; font-size: 12px;
            }
            /* ---------- 對話框 (Windows 深色模式下也維持淺色背景、深色文字) ---------- */
            QDialog, QMessageBox, QInputDialog { background: #ffffff; }
            QMessageBox QLabel, QInputDialog QLabel, QDialog QLabel { color: #0f172a; background: transparent; }
            QTabWidget::pane { border: 1px solid #e2e8f0; border-radius: 8px; background: #ffffff; top: -1px; }
            QTabBar::tab { background: #f1f5f9; color: #475569; padding: 7px 16px; border: 1px solid #e2e8f0;
                           border-bottom: none; border-top-left-radius: 7px; border-top-right-radius: 7px; margin-right: 2px; }
            QTabBar::tab:selected { background: #ffffff; color: #1d4ed8; font-weight: 600; }
            QMenu { background: #ffffff; border: 1px solid #e2e8f0; padding: 4px; }
            QMenu::item { padding: 6px 22px; border-radius: 5px; color: #0f172a; }
            QMenu::item:selected { background: #eff6ff; color: #1d4ed8; }
            QMenu::separator { height: 1px; background: #e2e8f0; margin: 4px 8px; }
            #helpNav { background: #f8fafc; border: none; border-right: 1px solid #e2e8f0; padding: 10px 6px; outline: 0; }
            #helpNav::item { padding: 5px 8px; border-radius: 6px; color: #334155; }
            #helpNav::item:hover { background: #eef2ff; }
            #helpNav::item:selected { background: #dbeafe; color: #1e3a8a; }
            #helpBrowser { background: #ffffff; border: none; }
            #aboutLogo { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2563eb, stop:1 #1e40af);
                         color: #ffffff; font-size: 17px; font-weight: 800; border-radius: 14px; }
            #aboutTitle { font-size: 20px; font-weight: 700; color: #0f172a; }
            #aboutSub { color: #64748b; }
            #aboutText { color: #334155; }
            #aboutLine { background: #e2e8f0; }
            #helpBtn { background: #ffffff; border: 1px solid #bfdbfe; color: #1d4ed8; border-radius: 15px; padding: 4px 12px; }
            #helpBtn:hover { background: #eff6ff; }
            #welcome { background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 12px; }
            #welcomeTitle { font-weight: 700; color: #1e3a8a; background: transparent; }
            #welcomeText { color: #1e40af; background: transparent; }

            QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
            QScrollBar::handle:vertical { background: #cbd5e1; border-radius: 4px; min-height: 24px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """


def build_stylesheet() -> str:
    return _QSS.replace("CHECK_SVG", write_check_icon())


def light_palette():
    """Fusion 樣式的淺色調色盤：避免 Windows 深色模式讓對話框變成深底 (文字被樣式表設為深色而看不清)"""
    from PySide6.QtGui import QColor, QPalette
    pal = QPalette()
    colors = {
        QPalette.Window: "#ffffff", QPalette.WindowText: "#0f172a", QPalette.Base: "#ffffff",
        QPalette.AlternateBase: "#f8fafc", QPalette.Text: "#0f172a", QPalette.Button: "#ffffff",
        QPalette.ButtonText: "#334155", QPalette.ToolTipBase: "#0f172a", QPalette.ToolTipText: "#f8fafc",
        QPalette.Highlight: "#2563eb", QPalette.HighlightedText: "#ffffff", QPalette.PlaceholderText: "#94a3b8",
        QPalette.Link: "#2563eb", QPalette.BrightText: "#ffffff",
    }
    for role, c in colors.items():
        pal.setColor(role, QColor(c))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor("#94a3b8"))
    return pal
