# Windows 應用程式數位簽章 (Code Signing) 完全實戰筆記

本文件專門針對 Windows 執行檔 (`.exe` / `.dll` / `.msi`) 的**數位簽章（Authenticode Code Signing）**技術進行深度剖析與實作教學，包含底層原理、自簽憑證建置、公司網域憑證串接、外部 PFX 憑證簽名、時間戳機制與自動化腳本說明。

---

## 目錄
1. [數位簽章的核心概念與底層原理](#1-數位簽章的核心概念與底層原理)
2. [為什麼要給 EXE 加入數位簽章？（四大實務效益）](#2-為什麼要給-exe-加入數位簽章四大實務效益)
3. [憑證三大來源對比：自簽 vs. 公司網域 (AD CS) vs. 商業憑證](#3-憑證三大來源對比自簽-vs-公司網域-ad-cs-vs-商業憑證)
4. [數位時間戳記 (Timestamping) 的關鍵作用](#4-數位時間戳記-timestamping-的關鍵作用)
5. [Windows 憑證存放區架構解析](#5-windows-憑證存放區架構解析)
6. [sign_exe.ps1 旗艦版腳本完全使用指南](#6-sign_exeps1-旗艦版腳本完全使用指南)
   - [6.1 參數總覽與設計機制](#61-參數總覽與設計機制)
   - [6.2 模式一：自動/自訂自簽憑證簽署](#62-模式一自動自訂自簽憑證簽署)
   - [6.3 模式二：使用公司網域憑證 (指紋模式)](#63-模式二使用公司網域憑證-指紋模式)
   - [6.4 模式三：使用外部 PFX 憑證檔案簽署](#64-模式三使用外部-pfx-憑證檔案簽署)
7. [如何向公司網管申請網域代碼簽名憑證？](#7-如何向公司網管申請網域代碼簽名憑證)
8. [企業內網批次分發與受信任部署 (GPO / certutil)](#8-企業內網批次分發與受信任部署-gpo--certutil)
9. [輔助腳本與常用驗證指令](#9-輔助腳本與常用驗證指令)
10. [常見問題與排錯指南 (FAQ)](#10-常見問題與排錯指南-faq)

---

## 1. 數位簽章的核心概念與底層原理

微軟的代碼簽名技術稱為 **Microsoft Authenticode**。其運作是結合「非對稱加密（RSA/ECC）」與「單向雜湊演算法（SHA-256）」的工程實踐：

```mermaid
sequenceDiagram
    autonumber
    actor Dev as 開發者 (簽章端)
    participant EXE as 應用程式 (ExcelSheetToPDF.exe)
    participant CA as 數位憑證 (私鑰)
    participant TS as 時間戳伺服器 (DigiCert)
    actor Win as 使用者電腦 (Windows OS)

    Dev->>EXE: 1. 計算 EXE 檔案的 SHA-256 雜湊摘要 (Digest)
    Dev->>CA: 2. 使用私鑰 (Private Key) 對摘要進行加密，產出「數位簽名」
    Dev->>TS: 3. 向權威時間戳伺服器請求附加上現在標準時間與戳記
    Dev->>EXE: 4. 將數位簽名、公鑰憑證、時間戳打包寫入 EXE 的 PE 檔頭 (Security Directory)
    
    Note over EXE,Win: 分發 EXE 至使用者電腦
    
    Win->>EXE: 5. 執行或右鍵查看：Windows 重新計算 EXE 雜湊
    Win->>EXE: 6. 使用公鑰解密數位簽名，比對兩者雜湊是否一致
    Note over Win: 若一致：保證檔案自簽名後未受竄改！
```

---

## 2. 為什麼要給 EXE 加入數位簽章？（四大實務效益）

### 效益 1：防禦竄改（Integrity 完整性）
- 未經簽章的程式只要被惡意軟體感染、植入木馬，或在網路傳輸過程中封包損壞，作業系統無法主動知曉。
- 有簽章的程式只要有 **1 個 byte** 被改動，數位簽章立即破裂失效，Windows 將主動提示檔案受損或被竄改。

### 效益 2：確立版權與身分（Authenticity 身分認證）
- 檔案內容屬性不再是冷冰冰的「未知的發行者」。
- 清楚標示出軟體的開發組織（如 `CN=MyCompany Tools, O=Internal Tools Team`），建立專業信任感。

### 效益 3：降低防毒軟體與 SmartScreen 誤報
- Windows Defender、SmartScreen 與現代 EDR 防毒軟體大多依賴「信譽評分系統（Reputation Score）」。
- 無簽名的 PyInstaller 封裝程式常被防毒軟體誤判為木馬（False Positive）。加入代碼簽名能顯著提升防毒軟體識別度，大幅降低誤殺機率。

### 效益 4：數位時間戳保護
- 軟體程式簽署時只要加入 RFC 3161 標準時間戳（如 DigiCert），就算憑證 3 年或 5 年後過期，**該 EXE 依然永遠被認定為合法有效**，不必因為憑證到期而重新打包舊版軟體。

---

## 3. 憑證三大來源對比：自簽 vs. 公司網域 (AD CS) vs. 商業憑證

許多開發者與企業 IT 常評估該使用哪種憑證，以下是全方位決策矩陣：

| 評估項目 | 自簽憑證 (Self-Signed) | 公司網域憑證 (Active Directory CA) | 商業公認憑證 (Commercial CA) |
| :--- | :--- | :--- | :--- |
| **費用** | **免費 (NT$ 0)** | **免費** (利用現有企業網域設施) | 每年約 NT$ 10,000 ~ 30,000 元 |
| **建置時間** | 5 秒內本機指令產出 | 1 分鐘內向公司網域申請取得 | 需 1~5 天人工審核公司統編/公證 |
| **防竄改能力** | **100% 相同 (SHA-256)** | **100% 相同 (SHA-256)** | **100% 相同 (SHA-256)** |
| **全公司同仁信任** | 需手動匯入一次 `.cer` 或 GPO 推播 | **全自動 100% 原生信任 (零警告)** | 全自動 100% 原生信任 (零警告) |
| **外部公眾信任** | 提示「未知的發行者」 | 提示「未知的發行者」 | 全世界 Windows 電腦皆原生信任 |
| **最佳適用場景** | 個人作品、單一部門內部工具 | **全公司跨部門、網域環境內部工具** | 對外公開銷售、官網發布的大眾軟體 |

> **結論**：若公司已建有 Windows AD 網域，**強烈建議優先使用「公司網域憑證」**，達到零花費、全公司電腦 100% 免提示信任的效果！

---

## 4. 數位時間戳記 (Timestamping) 的關鍵作用

代碼簽名憑證有有效期限（通常為 1~5 年）。
- **若無時間戳**：憑證過期當天，簽章立即變為「無效」，使用者點擊 EXE 會看到憑證過期紅字警告。
- **若有時間戳**：簽署時連線至國際公開標準時間戳伺服器（例如 `http://timestamp.digicert.com`），第三方機構會蓋上獨立的時間數位鋼印。Windows 驗證時發現：「雖然這張憑證現在過期了，但在簽署的當下（2026年）是完全合法的！」因此該 EXE 永遠有效。

本專案腳本一律預設附加 DigiCert 時間戳。

---

## 5. Windows 憑證存放區架構解析

Windows 將憑證依照用途與權限分層存放在以下目錄：

```text
Cert:\CurrentUser\ (目前使用者) 或 Cert:\LocalMachine\ (本機電腦)
│
├── My (個人憑證)
│   └── 存放自訂建立或網域配發的代碼簽名憑證 (含私鑰 Private Key，用於簽名)
│
├── TrustedPublisher (受信任的發行者)
│   └── 存放允許免提示直接執行的軟體發布者公鑰
│
└── Root (受信任的根憑證授權單位)
    └── Windows 最高信任階層，放在此處的憑證其簽發的檔案一律判定為安全
```

---

## 6. sign_exe.ps1 旗艦版腳本完全使用指南

專案內建的 [`sign_exe.ps1`](file:///D:/PY_Projects/sign_exe.ps1) 腳本採用智能適配架構，**同時支援三種簽署模式**。

### 6.1 參數總覽與設計機制

| 參數名稱 | 型態 | 預設值 | 說明 |
| :--- | :--- | :--- | :--- |
| `-ExePath` | String | `dist\ExcelSheetToPDF.exe` | 欲簽署的 EXE 檔案路徑。 |
| `-CertThumbprint` | String | 空字串 `""` | 模式二：指定電腦已安裝之**網域或本機憑證的指紋（Thumbprint）**。 |
| `-PfxPath` | String | 空字串 `""` | 模式三：外部 `.pfx` 或 `.p12` 憑證檔案路徑。 |
| `-PfxPassword` | String | 空字串 `""` | 模式三：外部 PFX 憑證的保護密碼。 |
| `-PublisherName` | String | `MyCompany Tools` | 模式一：自簽憑證的發布者名稱（CN）。 |
| `-Organization` | String | `Internal Tools Team` | 模式一：自簽憑證的組織名稱（O）。 |

---

### 6.2 模式一：自動/自訂自簽憑證簽署（最快速）

**適用情境**：電腦無網域憑證，需要快速為 EXE 加上數位身分與防竄改簽章。

#### 1. 預設執行（全自動建立/調用自簽憑證）：
```powershell
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1
```

#### 2. 自訂您的公司或個人名稱：
```powershell
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -PublisherName "台灣積體電路研發部" -Organization "自動化工具組"
```
- 腳本會自動檢查電腦是否已有同名憑證，若無則生成 5 年效期之 SHA-256 憑證。
- 自動加上 DigiCert 時間戳記。
- 自動將公開金鑰導出至 `dist\PublisherCert.cer` 供他人匯入信任。

---

### 6.3 模式二：使用公司網域憑證 (指紋模式，推薦企業使用)

**適用情境**：公司有 AD 網域，您已向 IT 申請或電腦中已有網域簽發的憑證。

#### 步驟 1：列出電腦中可用的代碼簽名憑證與其指紋（Thumbprint）
在 PowerShell 中執行：
```powershell
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-Table Subject, Thumbprint, NotAfter
```
輸出範例：
```text
Subject                                   Thumbprint                               NotAfter
-------                                   ----------                               --------
CN=IT Dept CodeSign, DC=corp, DC=local    252F638E10AB24822EB000CDEA88C6504952A04B 2028-12-31
```

#### 步驟 2：複製 Thumbprint 並執行簽署：
```powershell
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -CertThumbprint "252F638E10AB24822EB000CDEA88C6504952A04B"
```
簽署後，全公司所有加入該 AD 網域的電腦，雙擊該 EXE 皆能**原生 100% 受信任，完全零警示！**

---

### 6.4 模式三：使用外部 PFX 憑證檔案簽署

**適用情境**：資安部門給了您一個獨立的 `.pfx` 或 `.p12` 憑證檔（包含私鑰），或您購買了商業代碼簽名憑證檔案備份。

執行指令：
```powershell
powershell -ExecutionPolicy Bypass -File .\sign_exe.ps1 -PfxPath "C:\Certs\CompanyCodeSign.pfx" -PfxPassword "YourPassword123"
```
- 腳本會直接讀取該 PFX 檔案並注入數位簽章，不需要事先匯入 Windows 憑證存放區。

---

## 7. 如何向公司網管申請網域代碼簽名憑證？

若您希望在公司內獲取一張受公司所有電腦信任的代碼簽名憑證，步驟如下：

1. 在已加入公司網域的 Windows 電腦按 `Win + R`，輸入 `certmgr.msc` 開啟**憑證管理員**。
2. 展開 `個人` (Personal) ➜ `憑證` (Certificates)。
3. 在空白處按右鍵 ➜ **所有工作 (All Tasks)** ➜ **要求新憑證 (Request New Certificate...)**。
4. 點擊「下一步」，在清單中找到由公司發布的範本（例如名為 **「程式碼簽署」** 或 **「Code Signing」**）。
5. 勾選後點擊「註冊 (Enroll)」，系統即會向網域 CA 申請並在數秒內發放至您的「個人」存放區中。
6. 使用 `Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert` 即可看到該憑證指紋，隨即可代入 `sign_exe.ps1 -CertThumbprint`！

---

## 8. 企業內網批次分發與受信任部署 (GPO / certutil)

若使用「模式一（自簽憑證）」，要讓其他同事的電腦也享受「零警告」，有以下兩種標準分發途徑：

### 方法 1：隨附安裝指令（提供給同事）
將 `dist\ExcelSheetToPDF.exe` 與 `dist\PublisherCert.cer` 一起發給同事，同事以系統管理員身分跑一行指令即可永久信任：
```cmd
certutil -addstore -f "Root" PublisherCert.cer
certutil -addstore -f "TrustedPublisher" PublisherCert.cer
```

### 方法 2：AD 網域 GPO 統一推播
企業 IT 人員在網域控制站開啟「群組原則管理（GPMC）」：
1. 編輯指定 GPO ➜ `電腦設定` ➜ `Windows 設定` ➜ `安全性設定` ➜ `公開金鑰原則`。
2. 匯入 `PublisherCert.cer` 至「受信任的根憑證授權單位」與「受信任的發行者」。
3. 全體員工開機或更新原則後，該簽名工具自動成為公司內部可信軟體。

---

## 9. 輔助腳本與常用驗證指令

專案配套的其他腳本：

| 腳本檔案 | 說明 | 執行方式 |
| :--- | :--- | :--- |
| [`build.bat`](file:///D:/PY_Projects/build.bat) | 一鍵全自動：PyInstaller 打包 + 自動調用 `sign_exe.ps1` | 直接雙擊滑鼠 |
| [`verify_signature.ps1`](file:///D:/PY_Projects/verify_signature.ps1) | 快速檢驗 EXE 簽章狀態、發布者資訊、SHA-256 與時間戳 | `powershell -ExecutionPolicy Bypass -File .\verify_signature.ps1` |
| [`install_cert.ps1`](file:///D:/PY_Projects/install_cert.ps1) | 一鍵將導出的 `PublisherCert.cer` 安裝至當前使用者的受信任區 | `powershell -ExecutionPolicy Bypass -File .\install_cert.ps1` |

---

## 10. 常見問題與排錯指南 (FAQ)

### Q1：重新打包 EXE 後需要重新執行 sign_exe.ps1 嗎？
**需要！** 每次 PyInstaller 重新打包，EXE 內容雜湊（SHA-256）會改變，舊簽章隨之失效。  
👉 **解決方案**：直接執行 [`build.bat`](file:///D:/PY_Projects/build.bat)，它在打包成功後會自動自動執行簽章步驟。

### Q2：出現「時間戳伺服器連線超時」警告？
腳本設計有自動降級機制（Fallback）。若電腦處於無外網環境無法連線至 `http://timestamp.digicert.com`，腳本會自動切換為「離線標準簽署模式」，確保簽署作業 100% 順暢完成。

### Q3：如何驗證簽名真的成功了？
1. **圖形介面**：在 Windows 檔案總管對 `dist\ExcelSheetToPDF.exe` 按右鍵 ➜ [內容] ➜ 確認出現**【數位簽章】**分頁。
2. **腳本檢驗**：執行 `powershell -ExecutionPolicy Bypass -File .\verify_signature.ps1` 查看詳細簽章者與時間戳記。
