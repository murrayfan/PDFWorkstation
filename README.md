# PDF 全能大師 (PDF Master Toolbox)

使用 **Python + uv + PySide6 + PyMuPDF + pdf2docx + pypdf** 打造的本機離線全功能 PDF 工作台。  
具備類似 **[iLovePDF](https://www.ilovepdf.com/zh-tw)** 的高頻實用功能，**100% 本機離線處理，零資料外洩風險**，適合處理機密財務、人事與商業文件！

---

## 🌟 核心功能一覽 (iLovePDF 離線對應版)

| 功能模組 | 圖示 | 功能說明 | 核心技術 |
| :--- | :---: | :--- | :--- |
| **Excel 轉 PDF** | 📊 | 將 Excel 每個工作表獨立轉為單一 PDF，支援**滿版大字、寬度防換行截斷、強制保留格線**。 | 雙引擎 (COM + 向量繪圖) |
| **PDF 合併** | 🔗 | 將多個 PDF 拖曳加入、自由上下移動調整順序，一鍵合併為單一文件。 | `pypdf.PdfWriter` |
| **PDF 分割 / 提取** | ✂️ | 支援「每 1 頁拆成獨立 PDF」或「指定自訂頁碼範圍 (例如 `1-3, 5, 8-10`)」提取。 | `pypdf.PdfReader` |
| **PDF 轉 Word** | 📝 | 高保真將 PDF 轉為 `.docx`，保留原始表格邊框、段落結構、字體樣式與圖像。 | `pdf2docx` (AI 版面還原) |
| **PDF 轉 圖片** | 🖼️ | 支援 150/200/300 DPI 超高解析度將每頁導出為高品質 PNG 或 JPG 圖像。 | `pymupdf` (極速光柵化) |
| **浮水印 & 密碼保護** | 🔒 | 批次加入半透明傾斜文字浮水印、AES-128 高強度密碼加密保護、解除既有密碼。 | `pymupdf` + `pypdf` |

---

## 🚀 快速開始

### 1. 本地啟動開發模式
```bash
python -m uv run python main.py
```

### 2. 重新打包為獨立 EXE
雙擊滑鼠執行 `build.bat`，或在命令列執行：
```bash
python -m uv run pyinstaller --noconsole --onefile --clean --name "PDFMasterToolbox" main.py
```
打包完成後將自動調用 `sign_exe.ps1` 蓋上 Authenticode 數位簽章與 DigiCert 權威時間戳！

- 執行檔路徑：👉 `D:\PY_Projects\dist\PDFMasterToolbox.exe`

---

## 📂 專案檔案結構

- [`main.py`](file:///D:/PY_Projects/main.py)：全新升級的卡片式分頁工作台主程式。
- [`pdf_tools.py`](file:///D:/PY_Projects/pdf_tools.py)：iLovePDF 核心工具庫（合併、分割、轉 Word、轉圖片、浮水印、加密解鎖）。
- [`converter.py`](file:///D:/PY_Projects/converter.py)：Excel 轉 PDF 專用雙引擎模組。
- [`build.bat`](file:///D:/PY_Projects/build.bat)：Windows 一鍵自動化打包與數位簽章腳本。
- [`sign_exe.ps1`](file:///D:/PY_Projects/sign_exe.ps1)：Authenticode 數位簽署腳本（支援自簽、網域憑證、外部 PFX）。
- `dist/PDFMasterToolbox.exe`：已打包完成、包含全部 6 大功能的單一獨立綠色執行檔。
