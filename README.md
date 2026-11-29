# PDF 文件工作站 (PDF Workstation)

使用 **Python + uv + PySide6 + PyMuPDF + pdf2docx + pypdf + python-pptx + Office COM** 打造的本機離線全功能 PDF 工作台。  
提供與線上 PDF 工具網站相當的常用功能，**100% 本機離線處理，零資料外洩風險**，適合處理機密財務、人事與商業文件！

---

## 🌟 功能一覽（27 種工具）

| 分類 | 工具 |
| :--- | :--- |
| **整理 PDF** | 整理頁面（縮圖拖曳排序、旋轉、刪除、插入空白頁，可跨多個 PDF，支援復原）・合併 PDF（拖曳排序）・分割 PDF（每頁 / 依範圍 / 每 N 頁）・移除頁面・擷取頁面 |
| **最佳化** | 壓縮 PDF（低 / 推薦 / 極限三段，依實際 DPI 降採樣）・OCR 文字辨識（掃描檔 / 圖片轉可搜尋 PDF 或文字檔，使用 Windows 內建 OCR，繁中＋英文）・修復 PDF |
| **轉為 PDF** | HTML / 網頁轉 PDF（網址或 .html，使用內建 Edge 算圖，可選紙張、邊界、背景、單頁長圖）・圖片轉 PDF（A4 / Letter / 原尺寸，自動依 EXIF 轉正）・Word 轉 PDF・PowerPoint 轉 PDF・Excel 轉 PDF（每工作表一檔）・CAD 轉 PDF（DXF / DWG 向量輸出，保留圖層，支援配置頁與中文字型） |
| **從 PDF 轉出** | PDF 轉圖片（JPG / PNG，150–300 DPI）・PDF 轉 Word・PDF 轉 PowerPoint・PDF 轉 Excel（自動偵測表格） |
| **編輯 PDF** | 旋轉・加入頁碼・文字浮水印（支援中文）・裁切（自動去白邊 / 固定邊距） |
| **安全性** | 簽署 PDF（手寫 / 打字 / 上傳簽名，拖曳放置、縮放，可加日期與文字，簽名保存在本機）・比較 PDF（文字逐字 / 視覺外觀比對，左右並排標示差異，可匯出比較報告）・AES-256 加密・解除密碼・塗黑遮蔽（永久移除文字） |

共通行為：
- **永不覆蓋檔案**：輸出與既有檔案同名時自動加上 ` (1)`、` (2)`。
- **批次處理不中斷**：單一檔案失敗會列出原因並繼續處理其餘檔案，可隨時取消。
- **錯誤訊息中文化**：加密檔、損毀檔、檔案被其他程式開啟等情況都會說明處理方式。
- Word / PowerPoint 轉 PDF 需要本機安裝 Microsoft Office；Excel 未安裝時會改用內建引擎。

---

## 🚀 快速開始

### 1. 安裝相依套件
```bash
uv sync                      # 含開發工具 (pytest / pyinstaller / pyflakes)
```
> 沒有 uv 時：`.venv\Scripts\python.exe -m pip install -e . pytest pyinstaller pyflakes`

### 2. 啟動程式
```bash
uv run python main.py        # 或：uv run python -m pdf_master
```

### 3. 執行測試
```bash
uv run pytest                # 測試素材在暫存資料夾產生，不會留下檔案
```

### 4. 打包為獨立 EXE
雙擊 `scripts\build.bat`：依序 **執行測試 → PyInstaller 打包 → Authenticode 數位簽章**。
- 執行檔：`dist\PDFWorkstation.exe`
- 公鑰憑證：`dist\PublisherCert.cer`

> 若 Python 來自 miniconda / Anaconda，`build.bat` 會自動把 `<base>\Library\bin` 加入 PATH，
> 否則 PyInstaller 會漏掉 `libexpat.dll` 等 DLL，導致 EXE 啟動即閃退。

---

## 📂 專案結構

```
PY_Projects/
├── main.py                     啟動入口 (開發執行 / PyInstaller 進入點)
├── src/pdf_master/             應用程式套件
│   ├── app.py                  主視窗：首頁工具格、分類導覽、工具頁 (自動產生)、日誌區
│   ├── registry.py             工具註冊表：27 個工具的名稱、分類、選項與執行函式
│   ├── jobs.py                 任務環境：輸出路徑 (不覆蓋)、進度回報
│   ├── errors.py               例外 → 中文錯誤訊息
│   ├── organize.py             整理頁面：縮圖格線、背景算圖、拖曳排序、復原
│   ├── compare.py              比較 PDF 核心：文字兩層 diff、視覺像素比對、比較報告
│   ├── compare_page.py         比較 PDF 頁面：左右並排、變更清單、同步翻頁
│   ├── html2pdf.py             HTML 轉 PDF：Edge 無頭模式 + DevTools 協定列印
│   ├── dxf2pdf.py              CAD 轉 PDF：ezdxf 繪圖引擎輸出向量 PDF，中文字型自動替換
│   ├── ocr.py                  OCR：Windows 內建 OCR 引擎辨識，疊加隱形文字層產生可搜尋 PDF
│   ├── html_page.py            HTML 轉 PDF 頁面 (網址輸入)
│   ├── tool_page.py            自動產生的通用工具頁
│   ├── sign.py                 簽署 PDF：簽名建立對話框、簽名庫、頁面上拖曳 / 縮放
│   ├── help_content.py         使用教學內容：快速入門、各工具步驟、常見問題、快捷鍵
│   ├── help_dialog.py          使用教學視窗、關於視窗
│   ├── widgets.py              可重用元件：拖放區、檔案清單、卡片
│   ├── styles.py               QSS 樣式表
│   ├── worker.py               通用背景任務：逐檔隔離錯誤、整體進度、可取消
│   ├── pdf_tools.py            PDF 核心處理函式
│   └── excel_converter.py      Excel 轉 PDF 雙引擎 (Office COM / openpyxl + Qt)
├── tests/                      pytest 測試 (功能、旋轉頁渲染、端對端、UI 冒煙)
├── scripts/                    build.bat、sign_exe.ps1、verify_signature.ps1、install_cert.ps1
├── packaging/                  PyInstaller 設定 (PDFWorkstation.spec)
├── docs/                       數位簽章指南、設計說明、開發筆記
└── pyproject.toml / uv.lock
```

本機專用、不納入版控：`.venv/`、`build/`、`dist/`、`_archive/`（舊的一次性測試腳本與輸出）。

### 簽章相關腳本
| 腳本 | 用途 |
| :--- | :--- |
| `scripts\sign_exe.ps1` | Authenticode 簽署 (自簽 / 憑證指紋 / 外部 PFX) |
| `scripts\verify_signature.ps1` | 檢視 EXE 簽章、發布者、時間戳 |
| `scripts\install_cert.ps1` | 將 `PublisherCert.cer` 匯入受信任區 |

腳本可在任何目錄下執行，預設路徑一律以專案根目錄為基準。詳見 [docs/CODE_SIGNING_GUIDE.md](docs/CODE_SIGNING_GUIDE.md)。
