# PDF 全能大師 (PDF Master Toolbox)

使用 **Python + uv + PySide6 + PyMuPDF + pdf2docx + pypdf + Office COM** 打造的本機離線全功能 PDF 工作台。  
具備類似 **[iLovePDF](https://www.ilovepdf.com/zh-tw)** 的高頻實用功能，**100% 本機離線處理，零資料外洩風險**，適合處理機密財務、人事與商業文件！

---

## 🌟 核心功能一覽 (iLovePDF 離線對應版)

| 功能模組 | 圖示 | 功能說明 | 核心技術 |
| :--- | :---: | :--- | :--- |
| **Office 轉 PDF** | 📊 | 支援 **Excel (.xlsx/.xls/.xlsm)**、**Word (.docx/.doc)** 與 **PowerPoint (.pptx/.ppt)** 轉 PDF。<br>• Excel 每個工作表獨立轉 PDF、滿版大字、寬度防換行截斷、強制保留格線。<br>• 調用 Windows 原生 Office COM 引擎，100% 零跑版高保真轉換。 | 雙引擎 (Office COM + openpyxl/Qt 向量繪圖) |
| **圖片轉 PDF** | 🖼️ | 將多張手機拍照或掃描圖片 (JPG/PNG/BMP) 拖曳加入、自由調整順序，一鍵拼合成單一 PDF。 | `pymupdf` (極速無損轉換) |
| **PDF 合併** | 🔗 | 將多個 PDF 拖曳加入、自由上下移動調整順序，一鍵合併為單一文件。 | `pypdf.PdfWriter` |
| **PDF 分割 / 提取** | ✂️ | 支援「每 1 頁拆成獨立 PDF」或「指定自訂頁碼範圍 (例如 `1-3, 5, 8-10`)」提取。 | `pypdf.PdfReader` |
| **PDF 轉 Word** | 📝 | 高保真將 PDF 轉為 `.docx`，保留原始表格邊框、段落結構、字體樣式與圖像。 | `pdf2docx` (AI 版面結構還原) |
| **PDF 轉 圖片** | 🎨 | 支援 150/200/300 DPI 超高解析度將每頁導出為高品質 PNG 或 JPG 圖像。 | `pymupdf` (極速光柵化) |
| **旋轉 / 頁碼 / 壓縮** | 🛠️ | • **旋轉 PDF**：支援 90° / 180° / 270° 順時針批次旋轉，拯救反向掃描檔。<br>• **加入頁碼**：頁尾自動居中/靠右標註 `1 / 10` 或 `第 1 頁`。<br>• **PDF 壓縮**：深度垃圾回收、壓縮 font/image/stream 瘦身以利 Email 傳送。 | `pymupdf` (進階流處理) |
| **浮水印 & 安全加密** | 🔒 | • 批次加入半透明傾斜文字浮水印。<br>• AES-128 高強度密碼加密保護防竊取。<br>• 輸入密碼快速解除既有 PDF 限制。 | `pymupdf` + `pypdf` |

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

- 執行檔路徑：👉 `dist/PDFMasterToolbox.exe`

---

## 📂 專案檔案結構

- [`main.py`](file:///D:/PY_Projects/main.py)：卡片式 8 大分頁工作台主程式 (PySide6)。
- [`pdf_tools.py`](file:///D:/PY_Projects/pdf_tools.py)：iLovePDF 核心工具庫（Office轉檔、圖片轉PDF、合併、分割、轉Word、轉圖片、旋轉、頁碼、壓縮、浮水印、加密解鎖）。
- [`converter.py`](file:///D:/PY_Projects/converter.py)：Excel 轉 PDF 專用雙引擎模組。
- [`build.bat`](file:///D:/PY_Projects/build.bat)：Windows 一鍵自動化打包與數位簽章腳本。
- [`sign_exe.ps1`](file:///D:/PY_Projects/sign_exe.ps1)：Authenticode 數位簽署腳本（支援自簽、網域憑證、外部 PFX）。
- [`install_cert.ps1`](file:///D:/PY_Projects/install_cert.ps1)：自動匯入並信任自簽憑證腳本。
- [`verify_signature.ps1`](file:///D:/PY_Projects/verify_signature.ps1)：驗證 EXE 數位簽章完整性腳本。
- `dist/PDFMasterToolbox.exe`：已打包完成、包含全部 8 大功能的單一獨立綠色執行檔。
