"""
OCR 文字辨識：使用 Windows 內建的 OCR 引擎 (Windows.Media.Ocr)，不需另外安裝、不增加程式大小。

- 掃描 PDF / 圖片 → 「可搜尋 PDF」：保留原本的頁面影像，在文字位置疊上看不見的文字層，
  可以搜尋、選取、複製。
- 也可輸出純文字 (.txt)。
- 辨識語言取決於 Windows 已安裝的語言 (繁體中文 Windows 會有 zh-Hant-TW，並可辨識英文)。

winrt 只在實際辨識時才匯入 (背景執行緒)，避免和 Qt 主執行緒的 COM 設定互相干擾。
"""
import asyncio
import os
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

import pymupdf

MAX_DIM = 10000                       # Windows OCR 影像長邊上限 (像素)
DPI = {"fast": 200, "standard": 300, "high": 400}
MIN_TEXT_CHARS = 30                   # 頁面已有這麼多文字時視為「已有文字」
FONT_NAME = "ocrcjk"
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff")

_CJK = re.compile(r"[⺀-鿿豈-﫿＀-￯　-〿가-힯]")

NO_OCR_MSG = ("這台電腦的 Windows 沒有可用的 OCR 語言。請到「設定 → 時間與語言 → 語言與地區」，"
              "在「中文(繁體，台灣)」的語言選項中安裝「光學字元辨識」後再試一次。")


# ---------------------------------------------------------------- 辨識結果
@dataclass
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float


def _is_cjk(ch: str) -> bool:
    return bool(_CJK.match(ch))


def join_words(words: Sequence[str]) -> str:
    """Windows OCR 把每個中文字當成一個「字」；中文字之間不加空格，英數字之間保留空格。"""
    out = ""
    for w in words:
        if out and not (_is_cjk(out[-1]) or _is_cjk(w[0])):
            out += " "
        out += w
    return out


def group_segments(line: List[Word]) -> List[Word]:
    """把同一行中相鄰 (間距小) 的字合併成一段，文字層才會連續、搜尋時不會被空白切斷。"""
    segs: List[Word] = []
    cur: List[Word] = []
    for w in line:
        if cur:
            last = cur[-1]
            gap = w.x - (last.x + last.w)
            h = max(last.h, w.h)
            if gap > h * 1.2 or gap < -h:          # 距離太遠或換到別處 → 另起一段
                segs.append(_merge(cur))
                cur = []
        cur.append(w)
    if cur:
        segs.append(_merge(cur))
    return segs


def _merge(words: List[Word]) -> Word:
    x0 = min(w.x for w in words)
    y0 = min(w.y for w in words)
    x1 = max(w.x + w.w for w in words)
    y1 = max(w.y + w.h for w in words)
    return Word(join_words([w.text for w in words]), x0, y0, x1 - x0, y1 - y0)


# ---------------------------------------------------------------- Windows OCR
def available_languages() -> List[Tuple[str, str]]:
    """[(語言代碼, 顯示名稱)]；沒有 OCR 或非 Windows 時回傳空清單。"""
    try:
        from winrt.windows.media.ocr import OcrEngine
        return [(lang.language_tag, lang.display_name) for lang in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def _latin_engine(primary):
    """中日韓引擎辨識英數字 (如型號、Email) 較弱；有英文引擎時用來補正純英數字的行。"""
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    tag = primary.recognizer_language.language_tag.lower()
    if not tag.startswith(("zh", "ja", "ko")):
        return None
    for t, _n in available_languages():
        if t.lower().startswith("en"):
            return OcrEngine.try_create_from_language(Language(t))
    return None


def _bbox(line: List[Word]) -> Tuple[float, float, float, float]:
    return (min(w.x for w in line), min(w.y for w in line),
            max(w.x + w.w for w in line), max(w.y + w.h for w in line))


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def merge_latin(primary: List[List[Word]], latin: List[List[Word]]) -> List[List[Word]]:
    """主引擎辨識結果中「沒有任何中日韓文字」的行，改用位置重疊的英文引擎結果。"""
    if not latin:
        return primary
    boxes = [_bbox(line) for line in latin]
    out = []
    for line in primary:
        if not any(_is_cjk(ch) for w in line for ch in w.text):
            box = _bbox(line)
            best = max(range(len(latin)), key=lambda i: _iou(box, boxes[i]))
            if _iou(box, boxes[best]) > 0.4:
                line = latin[best]
        out.append(line)
    return out


def _normalize(text: str) -> str:
    """羅馬數字 Ⅰ Ⅱ… (中文引擎常把大寫 I / V 認成這些) 轉回一般英文字母"""
    return "".join(unicodedata.normalize("NFKC", c) if "Ⅰ" <= c <= "ⅿ" else c for c in text)


def _engine(lang: str):
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    if lang and lang != "auto":
        if not OcrEngine.is_language_supported(Language(lang)):
            names = "、".join(n for _t, n in available_languages()) or "無"
            raise ValueError(f"Windows 沒有安裝「{lang}」的 OCR 語言（目前可用：{names}）。")
        eng = OcrEngine.try_create_from_language(Language(lang))
    else:
        # 自動：優先使用中 / 日 / 韓文引擎 (同時也能辨識英數字)，否則依 Windows 語言設定
        eng = None
        for tag, _name in available_languages():
            if tag.lower().startswith(("zh", "ja", "ko")):
                eng = OcrEngine.try_create_from_language(Language(tag))
                break
        if eng is None:
            eng = OcrEngine.try_create_from_user_profile_languages()
    if eng is None:
        raise ValueError(NO_OCR_MSG)
    return eng


def _bitmap(pix: pymupdf.Pixmap):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    writer = DataWriter()
    writer.write_bytes(pix.samples_mv)
    return SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.GRAY8,
                                                  pix.width, pix.height)


def recognize(engine, pix: pymupdf.Pixmap) -> List[List[Word]]:
    """辨識灰階 Pixmap，回傳每一行的字 (像素座標)。"""
    async def run():
        return await engine.recognize_async(_bitmap(pix))

    result = asyncio.run(run())
    lines = []
    for line in result.lines:
        words = []
        for w in line.words:
            r = w.bounding_rect
            text = _normalize(w.text).strip()
            if text:
                words.append(Word(text, r.x, r.y, r.width, r.height))
        if words:
            lines.append(words)
    return lines


# ---------------------------------------------------------------- 文字層
def _render(page: pymupdf.Page, dpi: int) -> Tuple[pymupdf.Pixmap, float]:
    """依頁面顯示方向算圖；超過 OCR 影像上限時自動降低解析度。回傳 (pixmap, 像素→點 比例)"""
    longest = max(page.rect.width, page.rect.height) / 72
    dpi = min(dpi, int(MAX_DIM / max(longest, 1e-6)))
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    return pix, 72 / dpi


def add_text_layer(page: pymupdf.Page, lines: List[List[Word]], px_to_pt: float, font: pymupdf.Font) -> int:
    """在頁面上疊加看不見的文字 (render_mode=3)，位置與大小對齊辨識到的字。回傳寫入的段數。"""
    page.insert_font(fontname=FONT_NAME, fontbuffer=font.buffer)
    derot = page.derotation_matrix                 # 顯示座標 → 頁面原始座標
    rot = pymupdf.Matrix(page.rotation) if page.rotation else pymupdf.Identity
    n = 0
    for line in lines:
        for seg in group_segments(line):
            x, y, w, h = (v * px_to_pt for v in (seg.x, seg.y, seg.w, seg.h))
            if w <= 0 or h <= 0:
                continue
            fontsize = h * 0.95
            natural = font.text_length(seg.text, fontsize=fontsize)
            if natural <= 0:
                continue
            base = pymupdf.Point(x, y + h * 0.86) * derot      # 基線起點 (原始座標)
            morph = pymupdf.Matrix(w / natural, 1) * rot     # 水平縮放到剛好等寬，再配合頁面旋轉
            page.insert_text(base, seg.text, fontname=FONT_NAME, fontsize=fontsize,
                             render_mode=3, morph=(base, morph))
            n += 1
    return n


def _page_has_text(page: pymupdf.Page) -> bool:
    return len(page.get_text().strip()) >= MIN_TEXT_CHARS


def _open_input(src: str) -> pymupdf.Document:
    if os.path.splitext(src)[1].lower() in IMAGE_EXTS:
        with pymupdf.open(src) as img:
            data = img.convert_to_pdf()
        return pymupdf.open("pdf", data)
    from .pdf_tools import _open_pdf
    return _open_pdf(src)


def ocr_pdf(src: str, out_pdf: Optional[str], out_txt: Optional[str] = None, lang: str = "auto",
            quality: str = "standard", pages_mode: str = "auto",
            progress_cb: Optional[Callable[[dict], None]] = None) -> List[str]:
    """OCR 一個 PDF 或圖片檔。out_pdf / out_txt 至少給一個；回傳實際產出的檔案。

    pages_mode: auto (只辨識沒有文字的頁面) | all (所有頁面)
    """
    if not out_pdf and not out_txt:
        raise ValueError("請至少選擇一種輸出格式。")

    def report(cur, tot, msg=None):
        if progress_cb:
            info = {"current": cur, "total": tot}
            if msg:
                info["message"] = msg
            progress_cb(info)

    engine = _engine(lang)
    latin_engine = _latin_engine(engine)
    dpi = DPI.get(quality, 300)
    font = pymupdf.Font("cjk")
    doc = _open_input(src)
    outputs: List[str] = []
    try:
        total = doc.page_count
        texts: List[str] = []
        done = skipped = 0
        for i, page in enumerate(doc):
            report(i, total, f"  辨識第 {i + 1} / {total} 頁…")
            if pages_mode != "all" and _page_has_text(page):
                skipped += 1
                texts.append(page.get_text().strip())
                continue
            pix, px_to_pt = _render(page, dpi)
            lines = recognize(engine, pix)
            if latin_engine is not None:
                lines = merge_latin(lines, recognize(latin_engine, pix))
            texts.append("\n".join(join_words([w.text for w in line]) for line in lines))
            if out_pdf and lines:
                add_text_layer(page, lines, px_to_pt, font)
            done += 1
        report(total, total)

        if done == 0 and skipped:
            raise ValueError("這份 PDF 每一頁都已經有文字，不需要 OCR。"
                             "若文字無法正確複製，請把「辨識範圍」改為「所有頁面」。")
        if skipped:
            report(total, total, f"  {skipped} 頁原本就有文字，已略過")
        if not any(t.strip() for t in texts):
            report(total, total, "  ⚠ 沒有辨識到任何文字（可能是空白頁、圖片太模糊，或語言不符）")

        if out_pdf:
            tmp = out_pdf + ".part"
            doc.subset_fonts()
            doc.save(tmp, garbage=3, deflate=True)
            os.replace(tmp, out_pdf)
            outputs.append(out_pdf)
        if out_txt:
            body = "\n\n".join(f"===== 第 {i + 1} 頁 =====\n{t}" for i, t in enumerate(texts)) \
                if len(texts) > 1 else (texts[0] if texts else "")
            with open(out_txt, "w", encoding="utf-8-sig") as f:   # 含 BOM：記事本 / Excel 正確顯示中文
                f.write(body + "\n")
            outputs.append(out_txt)
    finally:
        doc.close()
        if out_pdf and os.path.exists(out_pdf + ".part"):
            os.remove(out_pdf + ".part")
    return outputs
