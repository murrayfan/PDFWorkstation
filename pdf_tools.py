import os
import re
from pathlib import Path
from typing import List, Callable, Optional, Dict, Any

from pypdf import PdfReader, PdfWriter
import pymupdf as fitz
from pdf2docx import Converter as DocxConverter

from converter import ExcelConverter

def parse_page_range(range_str: str, max_pages: int) -> List[int]:
    """
    解析頁碼字串，例如 '1-3, 5, 8-10' -> [1, 2, 3, 5, 8, 9, 10]
    頁碼從 1 開始計算
    """
    pages = set()
    parts = [p.strip() for p in range_str.split(",") if p.strip()]
    for part in parts:
        if "-" in part:
            sub = part.split("-")
            if len(sub) == 2:
                try:
                    start = int(sub[0])
                    end = int(sub[1])
                    for p in range(start, end + 1):
                        if 1 <= p <= max_pages:
                            pages.add(p)
                except ValueError:
                    pass
        else:
            try:
                p = int(part)
                if 1 <= p <= max_pages:
                    pages.add(p)
            except ValueError:
                pass
    return sorted(list(pages))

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
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> List[str]:
        return ExcelConverter.convert_file(
            excel_path=excel_path,
            output_dir=output_dir,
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
            writer.append(pdf)
        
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
        reader = PdfReader(pdf_path)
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
            
            clean_range = page_range.replace(" ", "").replace(",", "_")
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
        doc = fitz.open(pdf_path)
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
        doc = fitz.open(pdf_path)
        total = len(doc)
        
        for idx, page in enumerate(doc, start=1):
            if progress_cb:
                progress_cb({"type": "watermark_step", "current": idx, "total": total})
            
            rect = page.rect
            cx = rect.width / 2
            cy = rect.height / 2
            pt = fitz.Point(cx - 140, cy)
            rot_mat = fitz.Matrix(rotation)

            page.insert_text(
                pt,
                text=text,
                fontsize=36,
                color=color_rgb,
                fill_opacity=opacity,
                morph=(pt, rot_mat)
            )

        doc.save(output_path)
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
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        
        writer.encrypt(user_password=password, owner_password=password)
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
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        doc = fitz.open()
        total = len(image_paths)
        for idx, img_path in enumerate(image_paths, start=1):
            if progress_cb:
                progress_cb({
                    "type": "info",
                    "message": f"正在合併圖片 [{idx}/{total}]: {os.path.basename(img_path)}"
                })
            img = fitz.open(img_path)
            rect = img[0].rect
            pdfbytes = img.convert_to_pdf()
            img.close()
            img_pdf = fitz.open("pdf", pdfbytes)
            page = doc.new_page(width=rect.width, height=rect.height)
            page.show_pdf_page(rect, img_pdf, 0)
            img_pdf.close()
            
        doc.save(output_pdf)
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
        doc = fitz.open(pdf_path)
        total = len(doc)
        for idx, page in enumerate(doc, start=1):
            page.set_rotation((page.rotation + angle) % 360)
            if progress_cb:
                progress_cb({"type": "info", "message": f"已旋轉第 {idx}/{total} 頁"})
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
        doc = fitz.open(pdf_path)
        total = len(doc)
        for idx, page in enumerate(doc, start=1):
            if style == "number_total":
                txt = f"{idx} / {total}"
            else:
                txt = f"第 {idx} 頁"
            
            rect = page.rect
            # 計算水平置中位置 (大約置中偏底端 22 pt)
            text_width = len(txt) * 6
            pt = fitz.Point(rect.width / 2 - (text_width / 2), rect.height - 22)
            page.insert_text(pt, txt, fontsize=font_size, color=(0.25, 0.25, 0.25))
            if progress_cb:
                progress_cb({"type": "info", "message": f"已標註頁碼: {idx}/{total}"})
        
        doc.save(output_pdf)
        doc.close()
        return output_pdf

    # 12. PDF 壓縮 (Compress PDF)
    @staticmethod
    def compress_pdf(
        pdf_path: str,
        output_pdf: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> str:
        if progress_cb:
            progress_cb({"type": "info", "message": f"正在深度重構與壓縮資料流: {os.path.basename(pdf_path)}..."})
        doc = fitz.open(pdf_path)
        # 使用最高等級清理廢棄物件、壓縮資料流與圖片
        doc.save(
            output_pdf,
            garbage=4,
            deflate=True,
            clean=True,
            deflate_images=True,
            deflate_fonts=True
        )
        doc.close()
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
            doc = word.Documents.Open(abs_doc_path, ReadOnly=True)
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
