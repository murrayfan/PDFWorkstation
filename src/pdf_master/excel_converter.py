import os
import re
import html
from pathlib import Path
from typing import Callable, Optional, List, Dict, Any

# openpyxl 用於免 Office 模式
import openpyxl

# PySide6 用於免 Office 模式的高品質向量 PDF 繪製
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QTextDocument, QPageSize, QPageLayout, QPdfWriter
from PySide6.QtCore import QSizeF, QMarginsF

def sanitize_filename(name: str) -> str:
    """清理 Windows 檔名中的非法字元"""
    return re.sub(r'[\\/*?:"<>|]', '_', str(name)).strip()

_HEX_RE = re.compile(r"^[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
_CSS_ALIGN = {"left": "left", "right": "right", "center": "center",
              "centerContinuous": "center", "justify": "justify", "distributed": "justify"}


def _hex_rgb(color) -> Optional[str]:
    """
    取出 openpyxl Color 的 6 碼 RGB。主題色 / 索引色 (theme / indexed) 的 .rgb
    不是字串而是錯誤描述文字，必須排除，否則會產生破損的 HTML 屬性。
    """
    if color is None or getattr(color, "type", "rgb") != "rgb":
        return None
    rgb = getattr(color, "rgb", None)
    if not isinstance(rgb, str) or not _HEX_RE.match(rgb):
        return None
    return rgb[-6:].upper()


def check_excel_com_available() -> bool:
    """檢查本機是否有安裝微軟 Excel 並支援 COM 自動化"""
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

class ExcelConverter:
    """
    雙引擎 Excel 工作表轉 PDF 工具：
    1. COM 引擎 (依賴本機 Microsoft Excel，支援 PrintGridlines 強制顯示格線)
    2. 內建獨立引擎 (依賴 openpyxl + Qt PDF 向量繪製器，預設繪製清晰格線，完全免裝 Office)
    """

    @staticmethod
    def is_excel_installed() -> bool:
        return check_excel_com_available()

    @staticmethod
    def convert_file(
        excel_path: str,
        output_dir: Optional[str] = None,
        include_hidden: bool = False,
        engine: str = "auto",              # 'auto', 'com', 'builtin'
        orientation: str = "auto",          # 'auto', 'landscape', 'portrait'
        fit_to_page_wide: bool = True,      # 強制所有欄位符合 1 頁寬度 (不切斷換頁)
        no_wrap: bool = True,               # 防止單元格內容折行
        font_scale: float = 1.0,            # 字體與版面縮放比例 (0.85 ~ 1.5)
        show_gridlines: bool = True,        # 強制保留/顯示表格格線 (絕不遺失)
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> List[str]:
        """
        將單一 Excel 檔案中的每個 sheet 轉為個別的 PDF 檔案。
        """
        abs_excel_path = os.path.abspath(excel_path)
        if not os.path.exists(abs_excel_path):
            raise FileNotFoundError(f"找不到檔案：{abs_excel_path}")

        excel_file_stem = Path(abs_excel_path).stem
        out_folder = os.path.abspath(output_dir) if output_dir else os.path.dirname(abs_excel_path)
        os.makedirs(out_folder, exist_ok=True)

        chosen_engine = engine
        if chosen_engine == "auto":
            if ExcelConverter.is_excel_installed():
                chosen_engine = "com"
            else:
                chosen_engine = "builtin"

        elif chosen_engine == "com" and not ExcelConverter.is_excel_installed():
            raise ValueError("這台電腦沒有安裝 Microsoft Excel，請把「轉換引擎」改為「自動偵測」或「內建引擎」。")

        if chosen_engine == "com":
            try:
                return ExcelConverter._convert_with_com(
                    abs_excel_path=abs_excel_path,
                    out_folder=out_folder,
                    excel_file_stem=excel_file_stem,
                    include_hidden=include_hidden,
                    orientation=orientation,
                    fit_to_page_wide=fit_to_page_wide,
                    no_wrap=no_wrap,
                    show_gridlines=show_gridlines,
                    progress_callback=progress_callback
                )
            except Exception as e:
                if engine == "auto":
                    if progress_callback:
                        progress_callback({
                            "type": "warning",
                            "message": f"微軟 Excel 引擎調用異常 ({str(e)})，自動切換至內建獨立引擎轉換..."
                        })
                    return ExcelConverter._convert_with_builtin(
                        abs_excel_path=abs_excel_path,
                        out_folder=out_folder,
                        excel_file_stem=excel_file_stem,
                        include_hidden=include_hidden,
                        orientation=orientation,
                        no_wrap=no_wrap,
                        font_scale=font_scale,
                        show_gridlines=show_gridlines,
                        progress_callback=progress_callback
                    )
                raise e
        else:
            return ExcelConverter._convert_with_builtin(
                abs_excel_path=abs_excel_path,
                out_folder=out_folder,
                excel_file_stem=excel_file_stem,
                include_hidden=include_hidden,
                orientation=orientation,
                no_wrap=no_wrap,
                font_scale=font_scale,
                show_gridlines=show_gridlines,
                progress_callback=progress_callback
            )

    @staticmethod
    def _convert_with_com(
        abs_excel_path: str,
        out_folder: str,
        excel_file_stem: str,
        include_hidden: bool,
        orientation: str,
        fit_to_page_wide: bool,
        no_wrap: bool,
        show_gridlines: bool,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]]
    ) -> List[str]:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        excel = None
        wb = None
        generated_pdfs = []

        try:
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.Visible = False
            excel.DisplayAlerts = False
            excel.ScreenUpdating = False
            excel.AutomationSecurity = 3   # msoAutomationSecurityForceDisable：不執行活頁簿中的巨集

            wb = excel.Workbooks.Open(abs_excel_path, ReadOnly=True, UpdateLinks=False, AddToMru=False)
            sheets_to_export = []
            for sheet in wb.Worksheets:
                if include_hidden or sheet.Visible == -1:
                    sheets_to_export.append(sheet)

            total = len(sheets_to_export)
            if progress_callback:
                progress_callback({
                    "type": "file_started",
                    "file": abs_excel_path,
                    "engine": "Microsoft Excel COM 原生引擎",
                    "total_sheets": total
                })

            for idx, sheet in enumerate(sheets_to_export, start=1):
                sheet_name = sheet.Name
                safe_name = sanitize_filename(sheet_name)
                pdf_path = ExcelConverter._get_unique_pdf_path(out_folder, excel_file_stem, safe_name)

                if progress_callback:
                    progress_callback({
                        "type": "sheet_started",
                        "sheet_name": sheet_name,
                        "current": idx,
                        "total": total,
                        "pdf_name": os.path.basename(pdf_path)
                    })

                try:
                    used_range = sheet.UsedRange
                    col_count = used_range.Columns.Count if used_range else 1
                except Exception:
                    col_count = 1

                if no_wrap:
                    try:
                        sheet.Columns.AutoFit()
                    except Exception:
                        pass

                try:
                    ps = sheet.PageSetup

                    # 1. 強制顯示表格格線（關鍵：防止未手工劃框線時列印變白紙）
                    ps.PrintGridlines = show_gridlines

                    # 2. 紙張方向
                    if orientation == "landscape" or (orientation == "auto" and col_count > 6):
                        ps.Orientation = 2 # xlLandscape
                    elif orientation == "portrait":
                        ps.Orientation = 1 # xlPortrait
                    else:
                        ps.Orientation = 1

                    ps.CenterHorizontally = True

                    # 3. 寬度符合一頁寬
                    if fit_to_page_wide:
                        ps.Zoom = False
                        ps.FitToPagesWide = 1
                        try:
                            ps.FitToPagesTall = False
                        except Exception:
                            try:
                                ps.FitToPagesTall = 0
                            except Exception:
                                pass

                    # 設定標準邊距
                    ps.LeftMargin = excel.InchesToPoints(0.4)
                    ps.RightMargin = excel.InchesToPoints(0.4)
                    ps.TopMargin = excel.InchesToPoints(0.5)
                    ps.BottomMargin = excel.InchesToPoints(0.5)
                except Exception:
                    pass

                sheet.ExportAsFixedFormat(0, pdf_path)
                generated_pdfs.append(pdf_path)

                if progress_callback:
                    progress_callback({
                        "type": "sheet_done",
                        "sheet_name": sheet_name,
                        "pdf_path": pdf_path,
                        "current": idx,
                        "total": total
                    })
        finally:
            if wb:
                try:
                    wb.Close(SaveChanges=False)
                except Exception:
                    pass
            if excel:
                try:
                    excel.Quit()
                except Exception:
                    pass
            del wb
            del excel
            pythoncom.CoUninitialize()

        return generated_pdfs

    @staticmethod
    def _convert_with_builtin(
        abs_excel_path: str,
        out_folder: str,
        excel_file_stem: str,
        include_hidden: bool,
        orientation: str,
        no_wrap: bool,
        font_scale: float,
        show_gridlines: bool,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]]
    ) -> List[str]:
        """
        使用 openpyxl 讀取並透過 Qt 生成滿版、字體清晰且格線清晰的 PDF（免安裝 Office 引擎）
        """
        wb = openpyxl.load_workbook(abs_excel_path, data_only=True)
        sheets_to_export = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            if include_hidden or ws.sheet_state == 'visible':
                sheets_to_export.append(ws)

        total = len(sheets_to_export)
        if progress_callback:
            progress_callback({
                "type": "file_started",
                "file": abs_excel_path,
                "engine": "內建獨立引擎 (免安裝 Office)",
                "total_sheets": total
            })

        app = QApplication.instance()
        if not app:
            app = QApplication([])

        generated_pdfs = []

        for idx, ws in enumerate(sheets_to_export, start=1):
            sheet_name = ws.title
            safe_name = sanitize_filename(sheet_name)
            pdf_path = ExcelConverter._get_unique_pdf_path(out_folder, excel_file_stem, safe_name)

            if progress_callback:
                progress_callback({
                    "type": "sheet_started",
                    "sheet_name": sheet_name,
                    "current": idx,
                    "total": total,
                    "pdf_name": os.path.basename(pdf_path)
                })

            max_cols = ws.max_column or 1
            if orientation == "landscape" or (orientation == "auto" and max_cols > 6):
                page_orient = QPageLayout.Landscape
            elif orientation == "portrait":
                page_orient = QPageLayout.Portrait
            else:
                page_orient = QPageLayout.Portrait

            dpi = 150
            layout = QPageLayout(
                QPageSize(QPageSize.A4),
                page_orient,
                QMarginsF(12, 12, 12, 12)
            )

            writer = QPdfWriter(pdf_path)
            writer.setPageLayout(layout)
            writer.setResolution(dpi)

            paint_rect = layout.paintRectPixels(dpi)
            doc = QTextDocument()
            doc.setPageSize(QSizeF(paint_rect.width(), paint_rect.height()))

            html_table = ExcelConverter._sheet_to_html(ws, max_cols, no_wrap, font_scale, show_gridlines)
            doc.setHtml(html_table)
            doc.print_(writer)

            generated_pdfs.append(pdf_path)

            if progress_callback:
                progress_callback({
                    "type": "sheet_done",
                    "sheet_name": sheet_name,
                    "pdf_path": pdf_path,
                    "current": idx,
                    "total": total
                })

        wb.close()
        return generated_pdfs

    @staticmethod
    def _sheet_to_html(
        ws,
        max_cols: int,
        no_wrap: bool,
        font_scale: float = 1.0,
        show_gridlines: bool = True
    ) -> str:
        """
        將 openpyxl Worksheet 轉為滿版 (100% 寬度)、字體飽滿、格線清晰的 HTML 表格
        """
        max_row = ws.max_row or 1
        max_col = ws.max_column or 1

        merged_ranges = ws.merged_cells.ranges
        merged_map = {}
        skip_cells = set()

        for rng in merged_ranges:
            min_col, min_row, max_col_r, max_row_r = rng.bounds
            row_span = max_row_r - min_row + 1
            col_span = max_col_r - min_col + 1
            merged_map[(min_row, min_col)] = (row_span, col_span)
            
            for r in range(min_row, max_row_r + 1):
                for c in range(min_col, max_col_r + 1):
                    if (r, c) != (min_row, min_col):
                        skip_cells.add((r, c))

        col_weights = [1] * max_col
        for c_idx in range(1, max_col + 1):
            max_len = 2
            for r_idx in range(1, min(max_row + 1, 30)):
                val = ws.cell(row=r_idx, column=c_idx).value
                if val:
                    s = str(val)
                    char_len = sum(2 if ord(ch) > 127 else 1 for ch in s)
                    if char_len > max_len:
                        max_len = char_len
            col_weights[c_idx - 1] = max(max_len, 4)

        col_pcts = ExcelConverter._column_percentages(col_weights)

        if max_col <= 4:
            base_font = 13.0
            base_title = 22.0
            pad_v = 13
            pad_h = 12
        elif max_col <= 7:
            base_font = 11.5
            base_title = 20.0
            pad_v = 10
            pad_h = 10
        elif max_col <= 11:
            base_font = 10.0
            base_title = 17.0
            pad_v = 7
            pad_h = 8
        else:
            base_font = 8.5
            base_title = 15.0
            pad_v = 5
            pad_h = 6

        font_size = f"{base_font * font_scale:.1f}pt"
        title_size = f"{base_title * font_scale:.1f}pt"
        cell_pad = f"{int(pad_v * font_scale)}pt {int(pad_h * font_scale)}pt"
        header_pad = f"{int((pad_v + 1) * font_scale)}pt {int(pad_h * font_scale)}pt"

        wrap_css = "white-space: nowrap;" if no_wrap else ""
        border_css = "border: 1pt solid #cbd5e1;" if show_gridlines else "border: none;"
        header_border = "border: 1pt solid #1d4ed8;" if show_gridlines else "border: none;"

        html_lines = [
            "<!DOCTYPE html>",
            "<html><head><meta charset='utf-8'>",
            "<style>",
            "body { font-family: 'Segoe UI', 'Microsoft JhengHei', sans-serif; margin: 0; padding: 2pt; color: #0f172a; }",
            f"h2 {{ font-size: {title_size}; margin-bottom: 14pt; color: #0f172a; border-left: 6pt solid #2563eb; padding-left: 10pt; }}",
            f"table {{ border-collapse: collapse; width: 100%; font-size: {font_size}; margin-top: 6pt; }}",
            f"th {{ {header_border} background-color: #2563eb; color: #ffffff; font-weight: bold; padding: {header_pad}; text-align: left; vertical-align: middle; {wrap_css} }}",
            f"td {{ {border_css} padding: {cell_pad}; text-align: left; vertical-align: middle; {wrap_css} }}",
            "tr:nth-child(even) { background-color: #f8fafc; }",
            "</style></head><body>",
            f"<h2>{html.escape(ws.title)}</h2>",
            "<table width='100%' cellspacing='0' cellpadding='0'>"
        ]

        for r_idx in range(1, max_row + 1):
            row_cells = []
            is_first_row = (r_idx == 1)
            
            for c_idx in range(1, max_col + 1):
                if (r_idx, c_idx) in skip_cells:
                    continue

                cell = ws.cell(row=r_idx, column=c_idx)
                val = cell.value
                val_str = "" if val is None else str(val)

                span_attr = ""
                if (r_idx, c_idx) in merged_map:
                    r_span, c_span = merged_map[(r_idx, c_idx)]
                    if r_span > 1:
                        span_attr += f" rowspan='{r_span}'"
                    if c_span > 1:
                        span_attr += f" colspan='{c_span}'"

                width_attr = f" width='{col_pcts[c_idx - 1]}%'" if col_pcts[c_idx - 1] else ""

                cell_styles = []
                if cell.font and not is_first_row:
                    if cell.font.bold:
                        cell_styles.append("font-weight: bold;")
                    fg = _hex_rgb(cell.font.color)
                    if fg:
                        cell_styles.append(f"color: #{fg};")

                h_align = cell.alignment.horizontal if cell.alignment else None
                if h_align in _CSS_ALIGN:
                    cell_styles.append(f"text-align: {_CSS_ALIGN[h_align]};")

                if cell.fill and cell.fill.fill_type == "solid" and not is_first_row:
                    bg = _hex_rgb(cell.fill.start_color)
                    if bg and bg != "000000":
                        cell_styles.append(f"background-color: #{bg};")

                style_attr = f" style='{' '.join(cell_styles)}'" if cell_styles else ""
                tag = "th" if is_first_row else "td"
                escaped_val = html.escape(val_str).replace("\n", "<br>")
                row_cells.append(f"<{tag}{width_attr}{span_attr}{style_attr}>{escaped_val}</{tag}>")

            if row_cells:
                html_lines.append("<tr>" + "".join(row_cells) + "</tr>")

        html_lines.append("</table></body></html>")
        return "\n".join(html_lines)

    @staticmethod
    def _column_percentages(weights: List[int]) -> List[int]:
        """
        依內容長度分配欄寬百分比：每欄有最小寬度、總和恰為 100、且不會出現 0 或負值。
        欄數很多時最小寬度自動下修 (例如 30 欄時每欄至少 1%)。
        """
        n = len(weights)
        if n == 0:
            return []
        if n > 100:
            # 整數百分比無法讓每欄 >= 1%，交由排版引擎自動分配 (0 = 不指定寬度)
            return [0] * n
        min_pct = min(5.0, 100.0 / n * 0.5)
        total = float(sum(weights)) or 1.0
        raw = [max(w / total * 100.0, min_pct) for w in weights]
        scale = 100.0 / sum(raw)
        scaled = [r * scale for r in raw]
        pcts = [max(1, int(s)) for s in scaled]
        # 用最大餘數法補足/扣除差額，維持總和 100
        diff = 100 - sum(pcts)
        order = sorted(range(n), key=lambda i: scaled[i] - int(scaled[i]), reverse=diff > 0)
        i = 0
        while diff != 0 and i < n * 4:
            k = order[i % n]
            if diff > 0:
                pcts[k] += 1; diff -= 1
            elif pcts[k] > 1:
                pcts[k] -= 1; diff += 1
            i += 1
        return pcts

    @staticmethod
    def _get_unique_pdf_path(out_folder: str, stem: str, sheet_name: str) -> str:
        pdf_filename = f"{stem}_{sheet_name}.pdf"
        pdf_path = os.path.join(out_folder, pdf_filename)
        counter = 1
        while os.path.exists(pdf_path):
            pdf_path = os.path.join(out_folder, f"{stem}_{sheet_name}_{counter}.pdf")
            counter += 1
        return pdf_path
