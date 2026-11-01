# Excel 工作表轉 PDF 匯出工具：架構設計與程式碼詳解

本文件詳細記錄了「**Excel 工作表獨立 PDF 轉檔工具**」的設計架構、技術選型依據、核心程式碼逐層解析、以及打包為 `.exe` 執行檔的實踐細節。

---

## 目錄
1. [專案背景與需求分析](#1-專案背景與需求分析)
2. [實務技術選型與工具評估](#2-實務技術選型與工具評估)
3. [系統架構與雙引擎設計 (Dual-Engine)](#3-系統架構與雙引擎設計-dual-engine)
4. [核心程式碼逐層詳解](#4-核心程式碼逐層詳解)
   - [4.1 轉檔核心：`converter.py`](#41-轉檔核心-converterpy)
   - [4.2 UI 介面與多執行緒：`main.py`](#42-ui-介面與多執行緒-mainpy)
5. [實務難點與邊界防護機制](#5-實務難點與邊界防護機制)
6. [打包為單一 EXE 的工作原理](#6-打包為單一-exe-的工作原理)
7. [未來擴充建議](#7-未來擴充建議)

---

## 1. 專案背景與需求分析

在企業日常辦公與自動化流程中，常見一個包含十幾個至數十個工作表（Sheets）的龐大 Excel 試算表（例如每月薪資表、各門市營收表、年度各部門預算表）。若需要發送給不同業務窗口或存檔，往往需要手動逐一另存為 PDF。

### 核心功能需求
- **輸入支援**：支援滑鼠直接拖曳（Drag & Drop）或按鈕瀏覽檔案（支援單檔或批次多檔 `.xlsx`、`.xls`、`.xlsm`）。
- **轉換目標**：將每份 Excel 的**每個 Sheet** 獨立匯出為一個單獨的 PDF 檔案（1 Sheet = 1 PDF）。
- **命名規則**：輸出檔名需為 `{原Excel檔名}_{工作表名稱}.pdf`，若重複需具備防覆蓋序號遞增機制。
- **便攜分發**：需能打包為單一 `.exe` 執行檔，免安裝 Python 環境供其他人直接執行。

---

## 2. 實務技術選型與工具評估

### 2.1 套件與環境管理：為什麼選擇 `uv`？
- **傳統痛點**：標準 `pip` + `venv` 速度較慢，解析大型 Qt 套件（如 PySide6 約 200MB）下載與安裝時常耗時過長。
- **uv 優勢**：Astral 開發的 Rust 現代 Python 套件管理器，具備極速依賴解析、全自動虛擬環境鎖定（`uv.lock`）與跨平台一致性，適合敏捷開發與 CI/CD 打包。

### 2.2 GUI 視窗框架：為什麼選擇 `PySide6` (Qt for Python)？
- **拖曳原生支援**：Tkinter 原生不支援 Windows 檔案拖曳，需依賴外掛 `tkinterdnd2`（在 Python 3.12+ 容易發生 DLL 找不到問題）；而 PySide6 原生覆寫 `dragEnterEvent` 與 `dropEvent`，穩定性 100%。
- **多執行緒架構**：提供強大的 `QThread` 與信號槽機制（Signals & Slots），在長耗時轉檔過程中保持 UI 響應流暢，避免介面「未回應」白屏。
- **現代美觀**：支援完整的 QSS（Qt Style Sheets），可輕易打造現代扁平化、深淺色自適應介面。

### 2.3 轉檔技術：實務方案比較
在 Windows 平台上轉檔有兩大常見陣營：
1. **微軟官方 COM 介面 (`pywin32`)**：
   - *優點*：調用本地 `Excel.Application`，格式、公式、字體、圖表、分頁 100% 原版還原。
   - *致命缺點*：若接收 `.exe` 的電腦**沒有安裝微軟 Excel**，程式將直接因找不到 COM 類別而崩潰。
2. **純 Python 解析 (`openpyxl`) + 渲染引擎**：
   - *優點*：完全綠色免安裝 Office，到處都能跑。
   - *缺點*：純開源庫若要精確還原微軟 Excel 的複雜圖表與列印分頁較困難。

> **最佳實踐方案**：採取**「雙引擎自適應架構」**。電腦有裝 Excel 時優先啟用官方 COM 引擎；未裝 Office 時自動平滑降級（Fallback）使用內建獨立引擎，達到最佳效果與最高相容性的完美平衡。

---

## 3. 系統架構與雙引擎設計 (Dual-Engine)

系統整體由 **UI 互動層**、**後台工作者執行緒 (Worker)**、**雙引擎轉換層** 與 **檔案系統層** 組成：

```mermaid
flowchart TD
    subgraph UI_Layer ["前端 UI 介面 (PySide6)"]
        Drop["拖曳區 (DropArea)"]
        FileList["待處理檔案清單"]
        Settings["輸出目錄 / 隱藏工作表 / 引擎選擇"]
        Progress["進度條 (QProgressBar) & 日誌框"]
    end

    subgraph Thread_Layer ["非同步執行緒 (QThread)"]
        Worker["ConvertWorker (背景工作執行緒)"]
    end

    subgraph Core_Layer ["轉換核心模組 (converter.py)"]
        Router{"引擎路由決策器"}
        COMEngine["Microsoft Excel COM 引擎\n(win32com.client)"]
        BuiltinEngine["內建獨立引擎\n(openpyxl + Qt QPdfWriter)"]
    end

    subgraph Output_Layer ["輸出檔案"]
        PDF1["檔案A_工作表1.pdf"]
        PDF2["檔案A_工作表2.pdf"]
    end

    Drop -->|發送檔案路徑| FileList
    FileList -->|點擊開始轉換| Worker
    Settings -.-> Worker
    Worker -->|非阻塞調用| Router
    Worker -->|發送信號 (Signal)| Progress
    
    Router -->|本機有安裝 Excel| COMEngine
    Router -->|未安裝 Office 或調用失敗| BuiltinEngine
    
    COMEngine --> Output_Layer
    BuiltinEngine --> Output_Layer
```

---

## 4. 核心程式碼逐層詳解

### 4.1 轉檔核心：[`converter.py`](file:///D:/PY_Projects/converter.py)

#### 1. 檔名合法性清洗
Windows 檔案系統不允許檔名中包含 `\ / : * ? " < > |`，若工作表名稱包含斜線或問號（如 `財務分析(3/15)` 或 `營收?`），直接存檔會引發 `OSError`。
```python
def sanitize_filename(name: str) -> str:
    """清理 Windows 檔名中的非法字元，將其替換為底線 '_'"""
    return re.sub(r'[\\/*?:"<>|]', '_', str(name)).strip()
```

#### 2. 環境能力自動探測
透過輕量嘗試建立 COM 物件確認系統是否有微軟 Excel 註冊表資訊：
```python
def check_excel_com_available() -> bool:
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.Quit()
            del excel
            return True
        except Exception:
            return False
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        return False
```

#### 3. 引擎 A：微軟 Excel COM 原生匯出實作
- **`DispatchEx("Excel.Application")`**：強制開啟獨立的 Excel 程序，不影響使用者目前正在編輯的其他 Excel 視窗。
- **後台靜默模式**：
  ```python
  excel.Visible = False         # 視窗隱藏
  excel.DisplayAlerts = False   # 關閉提示視窗（如相容性警告）
  excel.ScreenUpdating = False  # 關閉畫面更新，大幅提升轉檔速度
  ```
- **單一 Sheet 匯出關鍵 API**：
  ```python
  # 參數 0 代表 xlTypePDF
  sheet.ExportAsFixedFormat(0, pdf_path)
  ```
- **資源安全釋放（關鍵）**：
  使用 `try...finally` 區塊，無論轉換成功或發生例外，務必執行 `wb.Close(False)` 與 `excel.Quit()`，並手動 `del` 物件解除引用，防止工作管理員中殘留大量幽靈 `EXCEL.EXE` 行程耗盡記憶體。

#### 4. 引擎 B：內建獨立引擎（免安裝 Office）
- **數據提取**：利用 `openpyxl.load_workbook(path, data_only=True)` 讀取已計算之公式結果值。
- **樣式與合併儲存格映射**：
  解析 `ws.merged_cells.ranges` 建立 `rowspan` 與 `colspan` 對應表；讀取儲存格字型粗細、文字對齊方式與背景色，封裝為現代自適應 HTML 結構。
- **向量 PDF 繪製**：
  ```python
  doc = QTextDocument()
  doc.setHtml(html_table)

  writer = QPdfWriter(pdf_path)
  # 當欄位超過 6 欄時自動轉為 A4 橫向 (Landscape)，避免欄位擠壓
  orientation = QPageLayout.Landscape if max_cols > 6 else QPageLayout.Portrait
  layout = QPageLayout(QPageSize(QPageSize.A4), orientation, QMarginsF(12, 12, 12, 12))
  writer.setPageLayout(layout)
  doc.print_(writer) # 將 HTML 完美光柵/向量化為高品質 PDF
  ```

---

### 4.2 UI 介面與多執行緒：[`main.py`](file:///D:/PY_Projects/main.py)

#### 1. 自訂檔案拖曳區 (`DropArea`)
透過繼承 `QFrame` 並啟用 `setAcceptDrops(True)`，覆寫三大事件：
- `dragEnterEvent`：檢查拖入的 MIME 資料是否包含 `.xlsx` / `.xls` / `.xlsm`，若是則將框線變為藍色，並接受操作 (`event.acceptProposedAction()`)。
- `dragLeaveEvent`：滑鼠移開時恢復原樣式。
- `dropEvent`：解構 URL 清單為本機路徑，並透過自訂信號 `files_dropped.emit(files)` 傳遞給主視窗。

#### 2. 非阻塞非同步工作者 (`ConvertWorker` + `QThread`)
若直接在主執行緒（Main GUI Thread）中執行轉檔迴圈，視窗將會完全無法點擊、反白卡死。
因此將轉檔邏輯放入 `ConvertWorker(QThread)`：
```python
class ConvertWorker(QThread):
    def run(self):
        # 在背景線程逐檔、逐工作表處理
        # 透過 signals.progress.emit(...) 將進度百分比送回主介面
```
主介面接收信號槽並更新：
```python
self.worker.signals.progress.connect(self.on_worker_progress)
self.worker.signals.finished.connect(self.on_worker_finished)
self.worker.signals.error.connect(self.on_worker_error)
```

---

## 5. 實務難點與邊界防護機制

### 難點 1：多執行緒下的 COM 初始化問題 (`CoInitialize`)
- **現象**：在 `QThread` 背景執行緒中調用 `win32com` 時，會噴出 `pywintypes.com_error: (-2147221008, '尚未呼叫 CoInitialize')`。
- **解法**：Windows COM 為單執行緒公寓模式（STA），**每個使用 COM 的子執行緒開頭必須先呼叫 `pythoncom.CoInitialize()`**，結束後在 `finally` 呼叫 `pythoncom.CoUninitialize()`。

### 難點 2：隱藏工作表（Hidden Sheets）
Excel 支援隱藏 Sheet（有些是設定檔或後台數據）。
- COM 引擎判斷：`sheet.Visible == -1`（`-1` 為 `xlSheetVisible`，`0` 為隱藏，`2` 為強烈隱藏）。
- 內建引擎判斷：`ws.sheet_state == 'visible'`。
- 介面上提供核取方塊「包含隱藏工作表」，供使用者自主決定是否轉出。

### 難點 3：重名檔名自動防覆蓋
若同名檔案已存在於輸出目錄中，程式會自動附加上序號尾綴（例如 `報表_1.pdf`、`報表_2.pdf`），防止誤覆蓋歷史資料。

---

## 6. 打包為單一 EXE 的工作原理

打包採用 **PyInstaller** 進行封裝，完整指令如下：
```bash
python -m uv run pyinstaller --noconsole --onefile --clean --name "ExcelSheetToPDF" main.py
```

### 打包關鍵參數解析：
- `--noconsole`：關閉 Windows 黑色的 CMD 控制台視窗，呈現純 GUI 視窗體驗。
- `--onefile`：將 Python 直譯器核心 DLL、PySide6 繪圖模組、Qt 二進位庫與所有 Python 原始碼壓縮封裝至單一 `.exe` 檔中。
- `--clean`：清理先前的快取，避免殘留過期的模組資訊。

### 執行時的自解壓原理：
當其他使用者雙擊 `ExcelSheetToPDF.exe` 時：
1. Bootloader 會在系統臨時目錄 `%TEMP%/_MEIxxxxxx` 自動解壓縮執行所需之最小依賴。
2. 啟動內建的 Python 直譯器並加載 `main.py`。
3. 程式關閉時，系統自動清理臨時資料夾，達成**完全免安裝、即開即用**的綠色軟體體驗。

---

## 7. 未來擴充建議

1. **密碼保護 Excel 解鎖**：
   在 `Workbooks.Open` 或 `openpyxl` 加入密碼參數，讓使用者可在介面輸入密碼後批次轉檔。
2. **PDF 頁面自訂配置**：
   可在設定卡片加入自訂紙張尺寸（如 A3、B4、Letter）或預設橫向/直向強制覆蓋。
3. **雲端檔案格式擴充**：
   支援 `.csv` 轉 PDF，或加入批次浮水印壓印功能。

