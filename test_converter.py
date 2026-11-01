import os
import openpyxl
from converter import ExcelConverter

def create_sample_excel(filename="sample_test.xlsx"):
    wb = openpyxl.Workbook()
    
    # Sheet 1: 銷售報表
    ws1 = wb.active
    ws1.title = "2026年度銷售報表"
    ws1.append(["月份", "產品名稱", "銷售量", "營收(NTD)"])
    ws1.append(["1月", "雲端伺服器", 50, 2500000])
    ws1.append(["2月", "邊緣運算裝置", 120, 1800000])
    ws1.append(["3月", "AI加速卡", 80, 4000000])
    
    # Sheet 2: 人事名單
    ws2 = wb.create_sheet(title="工程部門名單")
    ws2.append(["員工編號", "姓名", "職稱", "到職日"])
    ws2.append(["E001", "王小明", "架構師", "2023-01-15"])
    ws2.append(["E002", "李美華", "前端工程師", "2023-06-01"])
    ws2.append(["E003", "張志豪", "後端工程師", "2024-03-12"])

    # Sheet 3: 特殊符號 Sheet 名稱
    ws3 = wb.create_sheet(title="財務統計(Q1-Q4)")
    ws3.append(["項目", "預算", "實際支出", "結餘"])
    ws3.append(["研發費用", 5000000, 4800000, 200000])
    ws3.append(["行銷費用", 1200000, 1150000, 50000])

    wb.save(filename)
    print(f"已建立測試檔案：{os.path.abspath(filename)}")
    return os.path.abspath(filename)

if __name__ == "__main__":
    sample_path = create_sample_excel()
    print("\n--- 開始測試 Excel 轉 PDF 核心 ---")
    
    def log_cb(info):
        print("Progress Callback:", info)

    out_dir = os.path.join(os.path.dirname(sample_path), "test_output_pdf")
    pdfs = ExcelConverter.convert_file(sample_path, output_dir=out_dir, progress_callback=log_cb)
    
    print("\n--- 產出的 PDF 檔案列表 ---")
    for pdf in pdfs:
        print(f"✔ 成功產生: {pdf} (大小: {os.path.getsize(pdf)} bytes)")

