import os
import shutil
from pathlib import Path
from typing import List, Callable, Optional, Dict, Any

from pypdf import PdfReader, PdfWriter
import pymupdf as fitz
from pdf2docx import Converter as DocxConverter

from .excel_converter import ExcelConverter

def parse_page_range(range_str: str, max_pages: int) -> List[int]:
    """
    解析頁碼字串，例如 '1-3, 5, 8-10' -> [1, 2, 3, 5, 8, 9, 10]
    頁碼從 1 開始計算；範圍會先夾限在 [1, max_pages]，反向範圍 (5-3) 視同 3-5。
    """
    pages = set()
    parts = [p.strip() for p in range_str.replace("，", ",").split(",") if p.strip()]
    for part in parts:
        try:
            if "-" in part:
                a, b = (int(x) for x in part.split("-", 1))
                lo, hi = sorted((a, b))
                pages.update(range(max(lo, 1), min(hi, max_pages) + 1))
            else:
                p = int(part)
                if 1 <= p <= max_pages:
                    pages.add(p)
        except ValueError:
            continue
    return sorted(pages)


def _compact_ranges(pages: List[int]) -> str:
    """[1,2,3,5,8,9] -> '1-3_5_8-9'，供輸出檔名使用（只含數字與 - _）"""
    out, start = [], None
    for i, p in enumerate(pages):
        if start is None:
            start = p
        if i + 1 == len(pages) or pages[i + 1] != p + 1:
            out.append(str(start) if start == p else f"{start}-{p}")
            start = None
    return "_".join(out)


PAPER_SIZES = {"A4": (595.0, 842.0), "Letter": (612.0, 792.0)}

# 壓縮等級：超過 dpi_threshold 的圖片降到 dpi_target，並以 quality 重新 JPEG 壓縮
COMPRESS_LEVELS = {
    "low":         {"dpi_threshold": 225, "dpi_target": 200, "quality": 85},
    "recommended": {"dpi_threshold": 165, "dpi_target": 144, "quality": 70},
    "extreme":     {"dpi_threshold": 100, "dpi_target": 72,  "quality": 45},
}


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


class PdfLockedError(ValueError):
    """PDF 有開啟密碼，需先解除才能處理"""

    def __init__(self, path: str):
        super().__init__(f"「{os.path.basename(path)}」有密碼保護，請先使用「解除密碼」工具後再處理。")


# Office 以程式自動操作時，預設會執行文件內的巨集 (msoAutomationSecurityLow)；
# 轉檔前設為「強制停用」，只影響本次啟動的 Office，不會改動使用者的 Office 設定。
MSO_AUTOMATION_SECURITY_FORCE_DISABLE = 3


def _open_pdf(path: str) -> "fitz.Document":
    """以 PyMuPDF 開啟 PDF；有開啟密碼時拋出中文說明的 PdfLockedError"""
    doc = fitz.open(path)
    if doc.needs_pass:
        doc.close()
        raise PdfLockedError(path)
    return doc


def _read_pdf(path: str) -> PdfReader:
    """以 pypdf 開啟 PDF；有開啟密碼時拋出中文說明的 PdfLockedError"""
    reader = PdfReader(path)
    if reader.is_encrypted:
        # 僅有「權限密碼」(空的開啟密碼) 的檔案可直接讀取
        try:
            if reader.decrypt("") == 0:
                raise PdfLockedError(path)
        except PdfLockedError:
            raise
        except Exception:
            raise PdfLockedError(path)
    return reader


_CJK_FONT: Optional["fitz.Font"] = None


def _cjk_font() -> "fitz.Font":
    """PyMuPDF 內建的 Droid Sans Fallback，涵蓋中日韓與拉丁字元；存檔前以 subset_fonts() 只保留用到的字形。"""
    global _CJK_FONT
    if _CJK_FONT is None:
        _CJK_FONT = fitz.Font("cjk")
    return _CJK_FONT


_CJK_FONTNAME = "PMTcjk"


def _insert_text_visual(
    page: "fitz.Page",
    origin: "fitz.Point",
    text: str,
    fontsize: float,
    color: tuple,
    opacity: float = 1.0,
    pivot: Optional["fitz.Point"] = None,
    angle: float = 0,
) -> None:
    """
    以「使用者在畫面上看到的」座標寫入中英文字。
    對 /Rotate 頁面，先把座標換回未旋轉座標，再以 rotate=page.rotation 讓文字在畫面上保持水平。
    pivot/angle：繞畫面座標中的 pivot 再額外旋轉 angle 度 (逆時針)。
    """
    page.insert_font(fontname=_CJK_FONTNAME, fontbuffer=_cjk_font().buffer)
    derot = page.derotation_matrix
    kwargs = {}
    if pivot is not None and angle:
        kwargs["morph"] = (pivot * derot, fitz.Matrix(angle))
    page.insert_text(
        origin * derot, text,
        fontname=_CJK_FONTNAME, fontsize=fontsize, color=color,
        fill_opacity=opacity, rotate=page.rotation, **kwargs,
    )

class PDFMasterTools:
    """
    整合 iLovePDF 各大核心功能的本機離線處理工具庫
    """

    # 1. Excel 轉 PDF
    @staticmethod
    def excel_to_pdf(
        excel_path: str,
        output_dir: Optional[str] = None,
        orientation: str = "auto",
        fit_to_page_wide: bool = True,
        no_wrap: bool = True,
        font_scale: float = 1.0,
        show_gridlines: bool = True,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
        engine: str = "auto",
        include_hidden: bool = False,
    ) -> List[str]:
        return ExcelConverter.convert_file(
            excel_path=excel_path,
            output_dir=output_dir,
            engine=engine,
            include_hidden=include_hidden,
            orientation=orientation,
            fit_to_page_wide=fit_to_page_wide,
            no_wrap=no_wrap,
            font_scale=font_scale,
            show_gridlines=show_gridlines,
            progress_callback=progress_cb
        )

    # 2. PDF 合併 (Merge PDF)
    @staticmethod
    def merge_pdfs(
        pdf_paths: List[str],
        output_file: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        writer = PdfWriter()
        total = len(pdf_paths)
        for idx, pdf in enumerate(pdf_paths, start=1):
            if progress_cb:
                progress_cb({
                    "type": "merge_step",
                    "current": idx,
                    "total": total,
                    "file": os.path.basename(pdf)
                })
            writer.append(_read_pdf(pdf))

        with open(output_file, "wb") as f:
            writer.write(f)
        writer.close()
        return output_file

    # 3. PDF 分割 / 提取 (Split / Extract PDF)
    @staticmethod
    def split_pdf(
        pdf_path: str,
        output_dir: str,
        mode: str = "all_pages",  # 'all_pages' 或 'range'
        page_range: str = "",
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> List[str]:
        reader = _read_pdf(pdf_path)
        total_pages = len(reader.pages)
        stem = Path(pdf_path).stem
        os.makedirs(output_dir, exist_ok=True)
        generated = []

        if mode == "all_pages":
            for idx, page in enumerate(reader.pages, start=1):
                writer = PdfWriter()
                writer.add_page(page)
                out_path = os.path.join(output_dir, f"{stem}_page_{idx:03d}.pdf")
                with open(out_path, "wb") as f:
                    writer.write(f)
                writer.close()
                generated.append(out_path)
                if progress_cb:
                    progress_cb({"type": "split_step", "current": idx, "total": total_pages, "file": out_path})
        else:
            pages_to_keep = parse_page_range(page_range, total_pages)
            if not pages_to_keep:
                raise ValueError("指定之頁碼範圍無效或超出範圍！")
            
            writer = PdfWriter()
            for p_num in pages_to_keep:
                writer.add_page(reader.pages[p_num - 1])
            
            clean_range = _compact_ranges(pages_to_keep)
            out_path = os.path.join(output_dir, f"{stem}_extracted_{clean_range}.pdf")
            with open(out_path, "wb") as f:
                writer.write(f)
            writer.close()
            generated.append(out_path)
            if progress_cb:
                progress_cb({"type": "split_step", "current": len(pages_to_keep), "total": len(pages_to_keep), "file": out_path})

        return generated

    # 4. PDF 轉 Word (.docx)
    @staticmethod
    def pdf_to_word(
        pdf_path: str,
        output_docx: Optional[str] = None,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        if not output_docx:
            output_docx = str(Path(pdf_path).with_suffix(".docx"))
        
        if progress_cb:
            progress_cb({"type": "info", "message": f"正在解析並轉換為 Word 文件: {os.path.basename(pdf_path)}..."})
        
        _open_pdf(pdf_path).close()  # 先檢查是否有密碼，給出中文說明
        cv = DocxConverter(pdf_path)
        cv.convert(output_docx, start=0, end=None)
        cv.close()
        return output_docx

    # 5. PDF 轉 高解析度圖片 (PNG/JPG)
    @staticmethod
    def pdf_to_images(
        pdf_path: str,
        output_dir: str,
        img_format: str = "png", # 'png' 或 'jpg'
        dpi: int = 200,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> List[str]:
        doc = _open_pdf(pdf_path)
        total_pages = len(doc)
        stem = Path(pdf_path).stem
        os.makedirs(output_dir, exist_ok=True)
        generated = []

        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)

        for idx, page in enumerate(doc, start=1):
            if progress_cb:
                progress_cb({"type": "img_step", "current": idx, "total": total_pages})
            
            pix = page.get_pixmap(matrix=mat, alpha=(img_format.lower() == "png"))
            out_file = os.path.join(output_dir, f"{stem}_page_{idx:03d}.{img_format.lower()}")
            pix.save(out_file)
            generated.append(out_file)

        doc.close()
        return generated

    # 6. 加入浮水印 (Watermark)
    @staticmethod
    def add_watermark(
        pdf_path: str,
        output_path: str,
        text: str,
        opacity: float = 0.25,
        rotation: int = 45,
        color_rgb: tuple = (0.5, 0.5, 0.5),
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        doc = _open_pdf(pdf_path)
        total = len(doc)
        font = _cjk_font()

        for idx, page in enumerate(doc, start=1):
            if progress_cb:
                progress_cb({"type": "watermark_step", "current": idx, "total": total})

            rect = page.rect  # 使用者看到的頁面尺寸 (已含旋轉)
            # 字級隨頁面大小縮放，並確保旋轉後的文字不超出頁面
            fontsize = max(18.0, min(rect.width, rect.height) / 14)
            text_w = font.text_length(text, fontsize=fontsize)
            max_w = min(rect.width, rect.height) * 1.1
            if text_w > max_w:
                fontsize *= max_w / text_w
                text_w = max_w

            center = fitz.Point(rect.width / 2, rect.height / 2)
            # 基線起點：讓文字的視覺中心落在頁面中心，再以中心為軸旋轉
            origin = fitz.Point(center.x - text_w / 2, center.y + fontsize * 0.35)
            _insert_text_visual(page, origin, text, fontsize, color_rgb,
                                opacity=opacity, pivot=center, angle=rotation)

        doc.subset_fonts()
        doc.save(output_path, garbage=3, deflate=True)
        doc.close()
        return output_path

    # 7. PDF 密碼保護 / 加密 (Protect PDF)
    @staticmethod
    def protect_pdf(
        pdf_path: str,
        output_path: str,
        password: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        reader = PdfReader(pdf_path)
        if reader.is_encrypted:
            raise ValueError(f"「{os.path.basename(pdf_path)}」已有密碼保護，請先使用「解除密碼」後再重新加密。")
        writer = PdfWriter(clone_from=reader)

        # AES-256 (PDF 2.0 / R6)；需要 cryptography 套件
        writer.encrypt(user_password=password, owner_password=password, algorithm="AES-256")
        with open(output_path, "wb") as f:
            writer.write(f)
        writer.close()
        return output_path

    # 8. PDF 解鎖 / 移除密碼 (Unlock PDF)
    @staticmethod
    def unlock_pdf(
        pdf_path: str,
        output_path: str,
        password: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        reader = PdfReader(pdf_path)
        if reader.is_encrypted:
            res = reader.decrypt(password)
            if res == 0:
                raise ValueError("密碼錯誤，無法解鎖此 PDF 檔案！")
        
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        
        with open(output_path, "wb") as f:
            writer.write(f)
        writer.close()
        return output_path

    # ==================== 【新擴充 5 大剛需功能】 ====================

    # 9. 圖片轉 PDF (JPG/PNG to PDF)
    @staticmethod
    def images_to_pdf(
        image_paths: List[str],
        output_pdf: str,
        page_size: str = "original",   # 'original' | 'A4' | 'Letter'
        margin: float = 0,             # 頁邊距 (pt)，僅用於固定紙張尺寸
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """
        依清單順序將圖片拼成一份 PDF。
        - 依 EXIF 方向轉正 (手機直拍照片不會橫躺)
        - 固定紙張時：依圖片長寬自動選直/橫向，等比縮放置中
        - 以 insert_image 直接放入影像 (不包在 Form XObject 內)，
          壓縮工具才能正確判斷實際 DPI 並降採樣
        """
        doc = fitz.open()
        total = len(image_paths)
        for idx, img_path in enumerate(image_paths, start=1):
            if progress_cb:
                progress_cb({"current": idx - 1, "total": total,
                             "message": f"正在加入圖片 [{idx}/{total}]: {os.path.basename(img_path)}"})
            px_w, px_h, rotate = _image_size_and_rotation(img_path)
            if rotate in (90, 270):
                px_w, px_h = px_h, px_w
            # 原始尺寸以 96 DPI 換算 (與 Windows 相片檢視一致)
            img_w, img_h = px_w * 0.75, px_h * 0.75

            if page_size in PAPER_SIZES:
                w, h = PAPER_SIZES[page_size]
                if img_w > img_h:
                    w, h = h, w
                page = doc.new_page(width=w, height=h)
                box = page.rect + (margin, margin, -margin, -margin)
                scale = min(box.width / img_w, box.height / img_h)
                tw, th = img_w * scale, img_h * scale
                target = fitz.Rect(0, 0, tw, th) + (box.x0 + (box.width - tw) / 2, box.y0 + (box.height - th) / 2) * 2
            else:
                page = doc.new_page(width=img_w, height=img_h)
                target = page.rect
            page.insert_image(target, filename=img_path, rotate=rotate)

        doc.save(output_pdf, garbage=3, deflate=True)
        doc.close()
        return output_pdf

    # 10. 旋轉 PDF (Rotate PDF)
    @staticmethod
    def rotate_pdf(
        pdf_path: str,
        output_pdf: str,
        angle: int = 90, # 90, 180, 270
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        doc = _open_pdf(pdf_path)
        total = len(doc)
        for idx, page in enumerate(doc, start=1):
            page.set_rotation((page.rotation + angle) % 360)
            if progress_cb:
                progress_cb({"current": idx, "total": total})
        doc.save(output_pdf)
        doc.close()
        return output_pdf

    # 11. 加入頁碼 (Page Numbers)
    @staticmethod
    def add_page_numbers(
        pdf_path: str,
        output_pdf: str,
        style: str = "number_total", # 'number_total' (1 / 10), 'simple' (1)
        font_size: int = 11,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        doc = _open_pdf(pdf_path)
        total = len(doc)
        font = _cjk_font()
        for idx, page in enumerate(doc, start=1):
            txt = f"{idx} / {total}" if style == "number_total" else f"第 {idx} 頁"

            rect = page.rect  # 使用者看到的頁面 (已含旋轉)
            text_w = font.text_length(txt, fontsize=font_size)
            # 在「畫面座標」中置中、距底 22pt，再換算回未旋轉座標
            visual = fitz.Point(rect.width / 2 - text_w / 2, rect.height - 22)
            _insert_text_visual(page, visual, txt, font_size, (0.25, 0.25, 0.25))
            if progress_cb:
                progress_cb({"type": "page_num_step", "current": idx, "total": total})

        doc.subset_fonts()
        doc.save(output_pdf, garbage=3, deflate=True)
        doc.close()
        return output_pdf

    # 12. PDF 壓縮 (Compress PDF)
    @staticmethod
    def compress_pdf(
        pdf_path: str,
        output_pdf: str,
        level: str = "recommended",    # 'low' | 'recommended' | 'extreme'
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """
        對圖片降採樣並重新以 JPEG 壓縮，再清理物件與壓縮資料流。
        若結果反而比原檔大 (例如純文字 PDF)，則輸出原檔內容，確保不會越壓越大。
        """
        params = COMPRESS_LEVELS[level]
        doc = _open_pdf(pdf_path)
        n_pages = len(doc)
        done_xrefs: set = set()
        changed = 0
        for p_idx, page in enumerate(doc, start=1):
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in done_xrefs:
                    continue
                done_xrefs.add(xref)
                changed += _recompress_image(doc, page, img, **params)
            if progress_cb:
                progress_cb({"current": p_idx, "total": n_pages + 1})
        try:
            doc.subset_fonts()
        except Exception:
            pass  # 少數字型無法子集化，略過不影響結果
        doc.save(output_pdf, garbage=4, deflate=True, clean=True,
                 deflate_images=True, deflate_fonts=True, use_objstms=1)
        doc.close()

        before, after = os.path.getsize(pdf_path), os.path.getsize(output_pdf)
        if after >= before:
            shutil.copyfile(pdf_path, output_pdf)
            after = before
        if progress_cb:
            saved = (1 - after / before) * 100 if before else 0
            progress_cb({"current": 1, "total": 1,
                         "message": f"  {os.path.basename(pdf_path)}：{_fmt_size(before)} → {_fmt_size(after)}"
                                    f"（減少 {saved:.0f}%，重新壓縮 {changed} 張圖片）"})
        return output_pdf

    # 13. Word 轉 PDF (Office COM 引擎)
    @staticmethod
    def word_to_pdf(
        doc_path: str,
        output_pdf: Optional[str] = None,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        abs_doc_path = os.path.abspath(doc_path)
        if not output_pdf:
            output_pdf = str(Path(abs_doc_path).with_suffix(".pdf"))
        
        abs_output_pdf = os.path.abspath(output_pdf)
        if progress_cb:
            progress_cb({"type": "info", "message": f"正在調用 Microsoft Word 引擎轉檔: {os.path.basename(doc_path)}..."})

        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        word = None
        doc = None
        try:
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = False
            word.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE   # 不執行文件中的巨集
            doc = word.Documents.Open(abs_doc_path, ReadOnly=True, AddToRecentFiles=False,
                                      ConfirmConversions=False)
            # 17 = wdExportFormatPDF
            doc.ExportAsFixedFormat(abs_output_pdf, 17)
        finally:
            if doc:
                try:
                    doc.Close(SaveChanges=False)
                except Exception:
                    pass
            if word:
                try:
                    word.Quit()
                except Exception:
                    pass
            del doc
            del word
            pythoncom.CoUninitialize()

        return abs_output_pdf

    # 14. PowerPoint 轉 PDF (Office COM 引擎)
    @staticmethod
    def ppt_to_pdf(
        ppt_path: str,
        output_pdf: Optional[str] = None,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        abs_ppt_path = os.path.abspath(ppt_path)
        if not output_pdf:
            output_pdf = str(Path(abs_ppt_path).with_suffix(".pdf"))
        
        abs_output_pdf = os.path.abspath(output_pdf)
        if progress_cb:
            progress_cb({"type": "info", "message": f"正在調用 Microsoft PowerPoint 引擎轉檔: {os.path.basename(ppt_path)}..."})

        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        ppt = None
        pres = None
        try:
            ppt = win32com.client.DispatchEx("PowerPoint.Application")
            ppt.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE    # 不執行簡報中的巨集
            # 32 = ppSaveAsPDF
            pres = ppt.Presentations.Open(abs_ppt_path, ReadOnly=True, Untitled=False, WithWindow=False)
            pres.SaveAs(abs_output_pdf, 32)
        finally:
            if pres:
                try:
                    pres.Close()
                except Exception:
                    pass
            if ppt:
                try:
                    ppt.Quit()
                except Exception:
                    pass
            del pres
            del ppt
            pythoncom.CoUninitialize()

        return abs_output_pdf

    # ==================== 整理頁面 ====================

    @staticmethod
    def split_into_groups(
        pdf_path: str,
        output_dir: str,
        groups: List[List[int]],
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> List[str]:
        """依頁碼群組分割，每組輸出一個檔案，檔名標示頁碼範圍 (例：report_p1-3.pdf)"""
        src = _open_pdf(pdf_path)
        stem = Path(pdf_path).stem
        os.makedirs(output_dir, exist_ok=True)
        outputs = []
        for idx, pages in enumerate(groups, start=1):
            part = fitz.open()
            for p in pages:
                part.insert_pdf(src, from_page=p - 1, to_page=p - 1)
            out = os.path.join(output_dir, f"{stem}_p{_compact_ranges(sorted(pages))}.pdf")
            part.save(out, garbage=3, deflate=True)
            part.close()
            outputs.append(out)
            if progress_cb:
                progress_cb({"current": idx, "total": len(groups)})
        src.close()
        return outputs

    @staticmethod
    def page_count(pdf_path: str) -> int:
        doc = _open_pdf(pdf_path)
        n = len(doc)
        doc.close()
        return n

    @staticmethod
    def organize_pdf(
        pages: List[Dict[str, Any]],
        output_pdf: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """
        依頁面清單重組 PDF (可跨多個來源檔)。每個元素：
          {"src": 路徑, "page": 0 起算頁碼, "rotate": 額外順時針旋轉 0/90/180/270}
          {"blank": True, "width": pt, "height": pt}   空白頁
        輸出路徑可以與來源相同：先寫入暫存檔，關閉來源後再取代。
        """
        if not pages:
            raise ValueError("沒有任何頁面可以輸出，至少要保留 1 頁。")
        sources: Dict[str, "fitz.Document"] = {}
        out = fitz.open()
        tmp = output_pdf + ".tmp"
        try:
            for i, spec in enumerate(pages, start=1):
                if spec.get("blank"):
                    out.new_page(width=spec.get("width", 595), height=spec.get("height", 842))
                else:
                    src = spec["src"]
                    if src not in sources:
                        sources[src] = _open_pdf(src)
                    doc = sources[src]
                    pno = int(spec["page"])
                    if not 0 <= pno < len(doc):
                        raise ValueError(f"「{os.path.basename(src)}」沒有第 {pno + 1} 頁，檔案可能已被修改，請重新加入。")
                    out.insert_pdf(doc, from_page=pno, to_page=pno)
                rot = int(spec.get("rotate", 0)) % 360
                if rot:
                    page = out[-1]
                    page.set_rotation((page.rotation + rot) % 360)
                if progress_cb and (i % 20 == 0 or i == len(pages)):
                    progress_cb({"current": i, "total": len(pages) + 1})
            out.save(tmp, garbage=3, deflate=True)
        except BaseException:
            out.close()
            for d in sources.values():
                d.close()
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        out.close()
        for d in sources.values():
            d.close()
        try:
            os.replace(tmp, output_pdf)       # 原子取代：原檔要嘛不變，要嘛是完整的新檔
        except OSError:
            os.remove(tmp)                    # 例如原檔正被其他程式開啟；原檔不受影響
            raise
        if progress_cb:
            progress_cb({"current": 1, "total": 1, "message": f"  已輸出 {len(pages)} 頁"})
        return output_pdf

    @staticmethod
    def render_thumbnail(doc: "fitz.Document", page_index: int, max_px: int = 180):
        """把單頁縮成最長邊約 max_px 的 RGB 點陣圖 (依頁面本身的 /Rotate 顯示)，回傳 (w, h, stride, bytes)"""
        page = doc[page_index]
        r = page.rect
        zoom = max_px / max(r.width, r.height, 1)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.width, pix.height, pix.stride, bytes(pix.samples)

    @staticmethod
    def remove_pages(
        pdf_path: str,
        output_pdf: str,
        page_range: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """刪除指定頁碼 (例如 '2, 5-7')"""
        doc = _open_pdf(pdf_path)
        total = len(doc)
        to_delete = parse_page_range(page_range, total)
        if not to_delete:
            doc.close()
            raise ValueError(f"頁碼「{page_range}」無效或超出範圍（此檔共 {total} 頁）。")
        if len(to_delete) == total:
            doc.close()
            raise ValueError("不能刪除全部頁面，至少要保留 1 頁。")
        doc.delete_pages([p - 1 for p in to_delete])
        doc.save(output_pdf, garbage=3, deflate=True)
        doc.close()
        if progress_cb:
            progress_cb({"current": 1, "total": 1, "message": f"  已刪除 {len(to_delete)} 頁，剩餘 {total - len(to_delete)} 頁"})
        return output_pdf

    @staticmethod
    def extract_pages(
        pdf_path: str,
        output_pdf: str,
        page_range: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """只保留指定頁碼，依頁碼順序輸出成新檔"""
        doc = _open_pdf(pdf_path)
        total = len(doc)
        keep = parse_page_range(page_range, total)
        if not keep:
            doc.close()
            raise ValueError(f"頁碼「{page_range}」無效或超出範圍（此檔共 {total} 頁）。")
        doc.select([p - 1 for p in keep])
        doc.save(output_pdf, garbage=3, deflate=True)
        doc.close()
        if progress_cb:
            progress_cb({"current": 1, "total": 1, "message": f"  已擷取 {len(keep)} 頁"})
        return output_pdf

    # ==================== 從 PDF 轉出 ====================

    @staticmethod
    def pdf_to_excel(
        pdf_path: str,
        output_xlsx: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """
        偵測每頁表格，每個表格輸出為一個工作表。
        整份文件都找不到表格時，改為逐頁輸出文字行，避免產出空白檔案。
        """
        import openpyxl
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter

        doc = _open_pdf(pdf_path)
        total = len(doc)
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        table_count = 0

        def write_rows(ws, rows, header_bold=True):
            widths: Dict[int, int] = {}
            for r_idx, row in enumerate(rows, start=1):
                for c_idx, val in enumerate(row, start=1):
                    text = "" if val is None else str(val).replace("\n", " ").strip()
                    cell = ws.cell(r_idx, c_idx, _to_number(text))
                    if r_idx == 1 and header_bold:
                        cell.font = Font(bold=True)
                    width = sum(2 if ord(ch) > 127 else 1 for ch in text)
                    widths[c_idx] = max(widths.get(c_idx, 0), width)
            for c_idx, w in widths.items():
                ws.column_dimensions[get_column_letter(c_idx)].width = min(max(w + 2, 8), 60)

        for p_idx, page in enumerate(doc, start=1):
            if progress_cb:
                progress_cb({"current": p_idx - 1, "total": total})
            for t_idx, table in enumerate(page.find_tables().tables, start=1):
                rows = _drop_empty(table.extract())
                if not rows:
                    continue
                table_count += 1
                write_rows(wb.create_sheet(f"P{p_idx}-表{t_idx}"[:31]), rows)

        if table_count == 0:
            for p_idx, page in enumerate(doc, start=1):
                lines = [[ln] for ln in page.get_text().splitlines() if ln.strip()]
                write_rows(wb.create_sheet(f"第{p_idx}頁"), lines or [[""]], header_bold=False)
            if progress_cb:
                progress_cb({"current": total, "total": total, "message": "  ⚠ 未偵測到表格，已改為逐頁輸出文字"})
        elif progress_cb:
            progress_cb({"current": total, "total": total, "message": f"  偵測到 {table_count} 個表格"})

        doc.close()
        wb.save(output_xlsx)
        return output_xlsx

    @staticmethod
    def pdf_to_pptx(
        pdf_path: str,
        output_pptx: str,
        dpi: int = 150,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """每頁輸出為一張投影片 (以高解析度圖片呈現，版面完全一致，但文字不可直接編輯)"""
        import io
        from pptx import Presentation
        from pptx.util import Emu

        doc = _open_pdf(pdf_path)
        total = len(doc)
        prs = Presentation()
        first = doc[0].rect
        emu_per_pt = 12700
        prs.slide_width = Emu(int(first.width * emu_per_pt))
        prs.slide_height = Emu(int(first.height * emu_per_pt))
        blank = prs.slide_layouts[6]
        for idx, page in enumerate(doc, start=1):
            if progress_cb:
                progress_cb({"current": idx - 1, "total": total})
            png = page.get_pixmap(dpi=dpi, alpha=False).tobytes("png")
            slide = prs.slides.add_slide(blank)
            # 頁面大小不一時，等比縮放置中
            sw, sh = prs.slide_width, prs.slide_height
            pw, ph = page.rect.width * emu_per_pt, page.rect.height * emu_per_pt
            scale = min(sw / pw, sh / ph)
            w, h = int(pw * scale), int(ph * scale)
            slide.shapes.add_picture(io.BytesIO(png), (sw - w) // 2, (sh - h) // 2, w, h)
        doc.close()
        prs.save(output_pptx)
        if progress_cb:
            progress_cb({"current": total, "total": total})
        return output_pptx

    # ==================== 編輯 ====================

    @staticmethod
    def crop_pdf(
        pdf_path: str,
        output_pdf: str,
        mode: str = "auto",           # 'auto' 自動裁掉空白 | 'margin' 四邊各裁 margin_mm
        margin_mm: float = 10,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """設定每頁的裁切框 (CropBox)。原始內容仍保留在檔案中，可再還原。"""
        doc = _open_pdf(pdf_path)
        total = len(doc)
        cut = margin_mm * 72 / 25.4
        for idx, page in enumerate(doc, start=1):
            box = page.mediabox  # 未旋轉座標
            if mode == "auto":
                content = fitz.Rect()
                for kind, r in page.get_bboxlog():
                    if kind.startswith("ignore"):
                        continue
                    content |= fitz.Rect(r)
                if content.is_empty:
                    continue  # 空白頁不裁
                # get_bboxlog 與 mediabox / cropbox 同為未旋轉座標 (已用 90/180/270 度頁面實測)
                target = fitz.Rect(content.x0 - cut, content.y0 - cut, content.x1 + cut, content.y1 + cut) & box
            else:
                target = fitz.Rect(box.x0 + cut, box.y0 + cut, box.x1 - cut, box.y1 - cut)
            if target.width < 36 or target.height < 36:
                doc.close()
                raise ValueError(f"第 {idx} 頁裁切後過小，請減少裁切邊距。")
            page.set_cropbox(target)
            if progress_cb:
                progress_cb({"current": idx, "total": total})
        doc.save(output_pdf, garbage=3, deflate=True)
        doc.close()
        return output_pdf

    # ==================== 安全 ====================

    @staticmethod
    def redact_pdf(
        pdf_path: str,
        output_pdf: str,
        keywords: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """
        永久塗黑關鍵字 (以逗號或換行分隔)。文字會從檔案中真正移除，無法復原或複製。
        除了頁面內容，也清除關鍵字可能殘留的其他地方：書籤、註解、表單欄位、
        文件屬性與 XMP 中繼資料、JavaScript、頁面縮圖。
        """
        words = [w.strip() for w in keywords.replace("，", ",").replace("\n", ",").split(",") if w.strip()]
        if not words:
            raise ValueError("請輸入要塗黑的文字。")

        def has_kw(text) -> bool:
            return bool(text) and any(w in str(text) for w in words)

        def mask(text: str) -> str:
            for w in words:
                text = text.replace(w, "█" * len(w))
            return text

        doc = _open_pdf(pdf_path)
        total = len(doc)
        hits = extra = 0
        for idx, page in enumerate(doc, start=1):
            # 註解 / 表單欄位的文字內容 (不會被 search_for 找到)
            for annot in list(page.annots() or []):
                info = annot.info
                if has_kw(info.get("content")) or has_kw(info.get("title")) or has_kw(info.get("subject")):
                    page.delete_annot(annot)
                    extra += 1
            for widget in list(page.widgets() or []):
                if has_kw(widget.field_value) or has_kw(widget.field_label):
                    if isinstance(widget.field_value, str):
                        widget.field_value = mask(widget.field_value)
                    widget.field_label = mask(widget.field_label or "")
                    widget.update()
                    extra += 1
            for w in words:
                for r in page.search_for(w):
                    page.add_redact_annot(r, fill=(0, 0, 0))
                    hits += 1
            page.apply_redactions()
            if progress_cb:
                progress_cb({"current": idx, "total": total})

        toc = doc.get_toc(simple=False)
        if any(has_kw(t[1]) for t in toc):
            extra += sum(1 for t in toc if has_kw(t[1]))
            doc.set_toc([[t[0], mask(t[1]), t[2], t[3]] if len(t) > 3 else [t[0], mask(t[1]), t[2]] for t in toc])
        # 文件屬性、XMP、JavaScript、內嵌縮圖 (縮圖可能是塗黑前的頁面影像)
        doc.scrub(metadata=True, xml_metadata=True, javascript=True, thumbnails=True,
                  attached_files=False, embedded_files=False, clean_pages=False, hidden_text=False,
                  redactions=False, redact_images=0, remove_links=False, reset_fields=False, reset_responses=False)
        has_attachments = doc.embfile_count() > 0
        doc.save(output_pdf, garbage=4, deflate=True, clean=True)
        doc.close()
        if progress_cb:
            msg = f"  共塗黑 {hits} 處" if hits else "  ⚠ 頁面中找不到符合的文字（掃描檔請先 OCR）"
            if extra:
                msg += f"；另清除書籤 / 註解 / 表單中的 {extra} 處"
            progress_cb({"current": total, "total": total, "message": msg})
            if has_attachments:
                progress_cb({"current": total, "total": total,
                             "message": "  ⚠ 此 PDF 含有附件檔，附件內容無法自動塗黑，請自行確認"})
        return output_pdf

    # ==================== 最佳化 ====================

    @staticmethod
    def repair_pdf(
        pdf_path: str,
        output_pdf: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """以 MuPDF 重建交叉參照表並重新寫出，修復常見的損毀 / 截斷 PDF"""
        try:
            doc = fitz.open(pdf_path)
        except Exception as e:
            raise ValueError(f"「{os.path.basename(pdf_path)}」損毀嚴重，無法修復：{e}")
        if doc.needs_pass:
            doc.close()
            raise PdfLockedError(pdf_path)
        repaired = doc.is_repaired
        pages = len(doc)
        doc.save(output_pdf, garbage=4, deflate=True, clean=True)
        doc.close()
        if progress_cb:
            progress_cb({"current": 1, "total": 1,
                         "message": f"  {'已修復結構錯誤' if repaired else '未發現結構錯誤，已重新整理'}，共 {pages} 頁"})
        return output_pdf

    # ==================== 簽名 ====================

    @staticmethod
    def text_metrics() -> tuple:
        """CJK 字型的 (ascender, descender)；文字框高度 = fontsize * (asc - desc)"""
        f = _cjk_font()
        return f.ascender, f.descender

    @staticmethod
    def render_text_png(text: str, color=(0, 0, 0), fontsize: float = 48, dpi: int = 144) -> tuple:
        """
        以輸出時相同的字型把文字畫成透明背景 PNG，供預覽使用 (確保預覽與輸出長寬比一致)。
        回傳 (png_bytes, 寬 pt, 高 pt)
        """
        font = _cjk_font()
        asc, desc = font.ascender, font.descender
        w = max(font.text_length(text, fontsize), 1.0)
        h = fontsize * (asc - desc)
        doc = fitz.open()
        page = doc.new_page(width=w, height=h)
        page.insert_font(fontname=_CJK_FONTNAME, fontbuffer=font.buffer)
        page.insert_text((0, fontsize * asc), text, fontname=_CJK_FONTNAME, fontsize=fontsize, color=color)
        png = page.get_pixmap(dpi=dpi, alpha=True).tobytes("png")
        doc.close()
        return png, w, h

    @staticmethod
    def sign_pdf(
        pdf_path: str,
        output_pdf: str,
        placements: List[Dict[str, Any]],
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        """
        在頁面上放置簽名圖片或文字。rect 為「畫面上看到的」座標 (pt，已含頁面旋轉)：
          {"page": 0 起算, "kind": "image", "png": bytes, "rect": [x0, y0, x1, y1]}
          {"page": 0 起算, "kind": "text", "text": str, "color": (r, g, b), "rect": [...]}
        """
        if not placements:
            raise ValueError("尚未放置任何簽名或文字，請先在頁面上加入簽名。")
        doc = _open_pdf(pdf_path)
        try:
            asc, desc = PDFMasterTools.text_metrics()
            used_text = False
            for i, pl in enumerate(placements, start=1):
                pno = int(pl["page"])
                if not 0 <= pno < len(doc):
                    raise ValueError(f"此檔沒有第 {pno + 1} 頁。")
                page = doc[pno]
                r = fitz.Rect(pl["rect"])
                if r.is_empty:
                    continue
                if pl["kind"] == "image":
                    target = r * page.derotation_matrix
                    target.normalize()
                    page.insert_image(target, stream=pl["png"], rotate=page.rotation, keep_proportion=False)
                else:
                    fontsize = r.height / (asc - desc)
                    _insert_text_visual(page, fitz.Point(r.x0, r.y0 + fontsize * asc), pl["text"],
                                        fontsize, tuple(pl.get("color", (0, 0, 0))))
                    used_text = True
                if progress_cb:
                    progress_cb({"current": i, "total": len(placements) + 1})
            if used_text:
                doc.subset_fonts()
            doc.save(output_pdf, garbage=3, deflate=True)
        finally:
            doc.close()
        if progress_cb:
            pages = len({p["page"] for p in placements})
            progress_cb({"current": 1, "total": 1, "message": f"  已在 {pages} 頁放置 {len(placements)} 個簽名 / 文字"})
        return output_pdf


def _recompress_image(doc, page, img, dpi_threshold: int, dpi_target: int, quality: int) -> int:
    """
    將單張圖片依實際顯示 DPI 縮小並重新以 JPEG 壓縮；結果較小才替換。回傳 1 = 有替換。
    跳過：有透明遮罩 (smask) 的圖片、1-bit 黑白圖 (傳真/掃描文字，JPEG 反而更大)、極小圖示。
    """
    import io
    from PIL import Image

    xref, smask, width, height, bpc = img[0], img[1], img[2], img[3], img[4]
    if smask or bpc == 1 or width * height < 64 * 64:
        return 0
    rects = page.get_image_rects(xref)
    if not rects:
        return 0
    shown = max(rects, key=lambda r: r.width * r.height)
    if shown.width <= 0 or shown.height <= 0:
        return 0
    dpi = min(width / (shown.width / 72), height / (shown.height / 72))
    resize = dpi > dpi_threshold
    try:
        pix = fitz.Pixmap(doc, xref)
        if pix.alpha:
            return 0
        if pix.n not in (1, 3):                     # CMYK 等轉為 RGB
            pix = fitz.Pixmap(fitz.csRGB, pix)
        mode = "L" if pix.n == 1 else "RGB"
        im = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    except Exception:
        return 0
    if resize:
        scale = dpi_target / dpi
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True)
    new = buf.getvalue()
    old_len = len(doc.xref_stream_raw(xref) or b"")
    if not resize and len(new) > old_len * 0.9:     # 未縮圖時，省不到 10% 就不值得重壓
        return 0
    if len(new) >= old_len:
        return 0
    page.replace_image(xref, stream=new)
    return 1


# EXIF Orientation → insert_image 的 rotate (逆時針度數)；鏡像方向 (2/4/5/7) 以最接近的旋轉處理
_EXIF_TO_ROTATE = {3: 180, 4: 180, 5: 270, 6: 270, 7: 90, 8: 90}


def _image_size_and_rotation(path: str):
    """回傳 (像素寬, 像素高, 需要的 rotate)。只讀檔頭，不解碼整張圖片。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            orientation = im.getexif().get(0x0112, 1)
        return w, h, _EXIF_TO_ROTATE.get(orientation, 0)
    except Exception:
        pix = fitz.Pixmap(path)
        return pix.width, pix.height, 0


def _drop_empty(rows: List[List[Any]]) -> List[List[Any]]:
    """移除整列或整欄皆為空的儲存格 (表格偵測常因格線重疊多切出空白欄)"""
    blank = lambda v: v is None or str(v).strip() == ""  # noqa: E731
    rows = [r for r in rows if not all(blank(v) for v in r)]
    if not rows:
        return []
    width = max(len(r) for r in rows)
    rows = [list(r) + [None] * (width - len(r)) for r in rows]
    keep = [c for c in range(width) if not all(blank(r[c]) for r in rows)]
    return [[r[c] for c in keep] for r in rows]


def _to_number(text: str):
    """表格儲存格：可解析成數字的字串轉為數字 (含千分位)，其餘維持文字"""
    t = text.replace(",", "").replace(" ", "")
    if t and t.lstrip("-").replace(".", "", 1).isdigit() and not (len(t) > 1 and t[0] == "0" and t[1] != "."):
        try:
            return int(t) if "." not in t else float(t)
        except ValueError:
            pass
    return text
