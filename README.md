# Excel 工作表獨立 PDF 轉檔工具 (Excel Sheet to PDF Converter)

使用 **Python + uv + PySide6** 打造的現代化視窗工具。  
可將 `.xlsx`、`.xls`、`.xlsm` 檔案拖入或指定路徑後，將其中的**每個工作表 (Worksheet) 獨立匯出為個別的 PDF 檔案**。

---

## 🌟 核心特色

1. **支援拖曳操作 (Drag & Drop)**：
   - 支援單個或多個 Excel 檔案直接拖入視窗，亦提供傳統檔案選擇對話框。
2. **雙引擎智慧轉檔 (Dual-Engine Architecture)**：
   - **微軟 Excel 原生引擎 (COM)**：若本機已安裝 Microsoft Office，100% 原版匯出，排版、圖表、分頁零跑版。
   - **內建獨立引擎 (免裝 Office)**：若目標電腦未安裝微軟 Office，自動平滑切換為內建渲染引擎，照常輸出清晰的向量 PDF！
3. **多執行緒後台轉檔**：
   - 轉檔過程流暢不卡頓，具備即時進度條與詳細日誌。
4. **輸出彈性**：
   - 支援「原目錄輸出」或「自訂目錄輸出」，支援包含/排除隱藏工作表。
5. **已打上數位簽章的綠色單一執行檔 (.exe)**：
   - 支援 Authenticode SHA-256 數位簽章與 DigiCert 權威時間戳，防竄改且免安裝 Python 即開即用。

---

## 🚀 數位簽章腳本：`sign_exe.ps1` 使用說明

專案內建的 [`sign_exe.ps1`](file:///D:/PY_Projects/sign_exe.ps1) 支援**三大簽章模式**：

### 模式 1：自訂自簽憑證（最簡單、快速）
```powershell
# 預設簽名 (自動建立 5 年效期自簽憑證 + DigiCert 時間戳)
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1

# 自訂發布者名稱
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -PublisherName "您的公司或團隊名稱" -Organization "資訊部"
```

### 模式 2：使用公司網域憑證 (指紋模式，推薦企業使用)
```powershell
# 1. 查詢電腦中現有的代碼簽名憑證指紋
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-Table Subject, Thumbprint

# 2. 帶入指紋執行簽名
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -CertThumbprint "您的憑證指紋"
```

### 模式 3：使用外部 PFX 憑證檔案
```powershell
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -PfxPath "C:\path\to\cert.pfx" -PfxPassword "憑證密碼"
```

---

## 🛠️ 其他常用腳本清單

| 腳本檔案 | 說明 | 執行方式 |
| :--- | :--- | :--- |
| [`build.bat`](file:///D:/PY_Projects/build.bat) | **一鍵全自動建置**：PyInstaller 打包 + 自動執行數位簽署 | 雙擊滑鼠直接執行 |
| [`verify_signature.ps1`](file:///D:/PY_Projects/verify_signature.ps1) | **驗證簽章腳本**：查看 EXE 的簽署者、憑證指紋、時間戳資訊 | `powershell -ExecutionPolicy Bypass -File .\verify_signature.ps1` |
| [`install_cert.ps1`](file:///D:/PY_Projects/install_cert.ps1) | **憑證匯入腳本**：將公鑰註冊至本機受信任發行者，消除警示 | `powershell -ExecutionPolicy Bypass -File .\install_cert.ps1` |

---

## 📚 專案文檔與專題筆記

- 🛡️ [`CODE_SIGNING_GUIDE.md`](file:///D:/PY_Projects/CODE_SIGNING_GUIDE.md)：**數位簽章專題深度實戰筆記**（包含加密原理、自簽 vs 網域 vs 商業憑證、時間戳記、企業 GPO 部署與排錯指南）。
- 📘 [`PROJECT_DEV_NOTES.md`](file:///D:/PY_Projects/PROJECT_DEV_NOTES.md)：整體專案實踐筆記與模組架構回顧。
- 📑 [`DESIGN_AND_EXPLANATION.md`](file:///D:/PY_Projects/DESIGN_AND_EXPLANATION.md)：程式碼逐行詳解與系統邊界防護機制。
