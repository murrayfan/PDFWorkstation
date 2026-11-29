"""共用測試素材：全部在 pytest 的 tmp_path 內產生，不會污染專案目錄。"""
import openpyxl
import pymupdf
import pytest


def _build_pdf(path, pages=5, rotate=0, size=(595, 842)):
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=size[0], height=size[1])
        page.insert_text((72, 100), f"Page {i + 1} hello", fontsize=20)
        if rotate:
            page.set_rotation(rotate)
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.fixture
def make_pdf():
    """工廠 fixture：make_pdf(path, pages=5, rotate=0, size=(w, h)) -> str"""
    return _build_pdf


@pytest.fixture
def pdf5(tmp_path):
    """5 頁 A4 直式 PDF"""
    return _build_pdf(tmp_path / "src.pdf", pages=5)


@pytest.fixture
def png(tmp_path):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 300), True)
    pix.clear_with(200)
    path = tmp_path / "a.png"
    pix.save(str(path))
    return str(path)


@pytest.fixture
def big_jpg(tmp_path):
    """模擬手機照片 3000x4000"""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 3000, 4000), False)
    pix.clear_with(120)
    path = tmp_path / "big.jpg"
    pix.save(str(path))
    return str(path)


@pytest.fixture
def noisy_jpg(tmp_path):
    """模擬真實掃描 (隨機雜訊，JPEG 難以壓縮) 2480x3508 = A4 @ 300 DPI"""
    import os as _os
    w, h = 2480, 3508
    pix = pymupdf.Pixmap(pymupdf.csRGB, w, h, _os.urandom(w * h * 3), False)
    path = tmp_path / "scan.jpg"
    pix.save(str(path), jpg_quality=80)
    return str(path)


@pytest.fixture
def table_pdf(tmp_path):
    """含一個 3x3 格線表格的 PDF"""
    doc = pymupdf.open()
    page = doc.new_page()
    x0, y0, cw, rh = 72, 100, 120, 24
    rows = [["品名", "數量", "金額"], ["蘋果", "3", "1,200"], ["香蕉", "12", "360"]]
    font = pymupdf.Font("cjk")
    page.insert_font(fontname="cjk", fontbuffer=font.buffer)
    for r in range(4):
        page.draw_line((x0, y0 + r * rh), (x0 + 3 * cw, y0 + r * rh))
    for c in range(4):
        page.draw_line((x0 + c * cw, y0), (x0 + c * cw, y0 + 3 * rh))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            page.insert_text((x0 + c * cw + 6, y0 + r * rh + 16), val, fontname="cjk", fontsize=11)
    path = tmp_path / "table.pdf"
    doc.save(str(path))
    return str(path)


@pytest.fixture
def sample_xlsx(tmp_path):
    """多工作表活頁簿 (含中文與特殊符號工作表名稱)"""
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "2026年度銷售報表"
    ws1.append(["月份", "產品名稱", "銷售量", "營收(NTD)"])
    ws1.append(["1月", "雲端伺服器", 50, 2500000])
    ws1.append(["2月", "邊緣運算裝置", 120, 1800000])
    ws2 = wb.create_sheet("工程部門名單")
    ws2.append(["員工編號", "姓名", "職稱"])
    ws2.append(["E001", "王小明", "架構師"])
    ws3 = wb.create_sheet("財務統計(Q1-Q4)")
    ws3.append(["項目", "預算"])
    ws3.append(["研發費用", 5000000])
    path = tmp_path / "sample.xlsx"
    wb.save(str(path))
    return str(path)


@pytest.fixture(autouse=True)
def _isolated_signature_dir(tmp_path, monkeypatch):
    """簽名庫改用暫存資料夾，測試不寫入使用者的 %APPDATA%"""
    monkeypatch.setenv("PDFMASTER_SIG_DIR", str(tmp_path / "signatures"))


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """使用者設定改寫到暫存 ini，測試不修改 Windows 登錄中的真實設定"""
    monkeypatch.setenv("PDFMASTER_SETTINGS_INI", str(tmp_path / "settings.ini"))


@pytest.fixture(autouse=True)
def _no_blocking_save_dialog(monkeypatch):
    """單一檔案完成後的「另存新檔」視窗預設當作按取消 (自動命名)，避免測試卡住；個別測試可再覆寫"""
    from PySide6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
