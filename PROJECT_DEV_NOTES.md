# Excel 工作表轉 PDF 桌面工具：整體專案實踐筆記

本文件整理了「Excel 工作表獨立 PDF 轉檔工具」從需求立案、架構選型、程式編寫、打包編譯至數位簽章的完整專案開發筆記。

---

## 專案核心技術棧

- **專案與依賴管理**：[`uv`](https://github.com/astral-sh/uv)（極速 Rust-based Python 套件管理器）
- **圖形使用者介面**：`PySide6` (Qt 6.12)
- **轉檔引擎架構**：雙引擎架構（微軟 COM 原生引擎 + openpyxl 獨立引擎）
- **發行打包工具**：`PyInstaller` (獨立單一免安裝 EXE)
- **安全代碼簽署**：Microsoft Authenticode + SHA-256 + DigiCert 時間戳

---

## 專案檔案結構總覽

```text
D:\PY_Projects/
├── main.py                    # PySide6 GUI 桌面程式主入口 (拖曳區、進度條、日誌框)
├── converter.py               # 核心轉檔模組 (雙引擎路由、檔名清理、COM 資源管理)
├── test_converter.py          # 核心轉檔功能自動化測試腳本
│
├── build.bat                  # 一鍵自動化：打包 EXE + 自動執行數位簽章
├── sign_exe.ps1               # 數位簽章腳本 (建立自簽憑證、簽署 EXE、導出 .cer)
├── verify_signature.ps1       # 數位簽章驗證腳本 (檢視簽署者、指紋、時間戳)
├── install_cert.ps1           # 憑證匯入信任腳本 (安裝至受信任發行者)
│
├── dist/                      # 發布輸出目錄
│   ├── ExcelSheetToPDF.exe   # 已打包並完成數位簽署的獨立執行檔
│   └── PublisherCert.cer      # 導出的自簽公開憑證公鑰
│
├── README.md                  # 專案簡介與快速使用指南
├── DESIGN_AND_EXPLANATION.md  # 程式碼逐行詳解與架構設計文檔
├── CODE_SIGNING_GUIDE.md      # 數位簽章專題深度實戰筆記
└── PROJECT_DEV_NOTES.md       # 整體專案實踐筆記 (本文件)
```

---

## 專案實務要點回顧

### 1. 雙引擎架構（解決 Office 相容性問題）
- **痛點**：純依賴微軟 Office COM 物件，在沒裝 Office 的電腦會報錯崩潰；若純用開源庫，排版又容易跑版。
- **解法**：設計路由層。優先調用本機微軟 Excel 引擎（100% 原版列印效果）；若本機未裝 Office，自動平滑切換至內建引擎（透過 openpyxl 解析結構 + Qt QPdfWriter 向量繪製自適應 PDF），做到**隨處可用、永不崩潰**。

### 2. COM 物件的生命週期與安全釋放
- 在使用 `win32com.client` 時，透過 `try...finally` 嚴格確保呼叫 `wb.Close(SaveChanges=False)` 與 `excel.Quit()`。
- 子執行緒呼叫 COM 必須在開頭呼叫 `pythoncom.CoInitialize()`，結束在 `pythoncom.CoUninitialize()`，防止 STA 單執行緒公寓錯誤。

### 3. 多執行緒與防止 UI 卡死
- 轉檔屬 I/O 阻塞型操作，採用 `ConvertWorker(QThread)`。
- 前後端透過 Qt 自訂信號（`signals.progress.emit`）傳遞即時百分比與處理日誌，介面操作流暢不延遲。

### 4. 數位簽章與發行信任
- EXE 封裝後透過內建 PowerShell 腳本打上自訂數位簽章與公認時間戳，防竄改並建立來源識別。

