"""
DXF / DWG 轉 PDF：以 ezdxf 繪圖引擎直接輸出向量 PDF (線條可無限放大、保留圖層)。

- DXF 不需任何外部程式。
- DWG 需安裝免費的 ODA File Converter (ezdxf.addons.odafc 會自動尋找)。
- 圖面含中文但字型 (SHX 或英文 TTF) 沒有中文字形時，自動改用 Windows 內建的中文字型，
  避免中文變成方框。
"""
import os
import re
from typing import Callable, List, Optional, Tuple

import pymupdf

# 紙張尺寸 (mm, 直向寬 x 高)
PAPER_MM = {
    "A4": (210, 297), "A3": (297, 420), "A2": (420, 594), "A1": (594, 841), "A0": (841, 1189),
    "Letter": (215.9, 279.4),
}
MARGIN_MM = 10
FIT_LONG_SIDE_MM = 420          # 「依圖面比例」時，頁面長邊 = A3 長邊

# 依序嘗試的中文字型 (Windows 內建)
CJK_FONTS = ["msjh.ttc", "mingliu.ttc", "msyh.ttc", "kaiu.ttf", "simsun.ttc"]
_CJK_RE = re.compile(r"[⺀-鿿豈-﫿＀-￯　-〿가-힯]")
_CJK_FONT_HINT = ("msjh", "mingliu", "msyh", "kaiu", "simsun", "simhei", "simkai", "simfang",
                  "cjk", "jhenghei", "yahei", "dfkai")
TEXT_TYPES = "TEXT MTEXT ATTRIB ATTDEF"


def _load(path: str):
    import ezdxf
    from ezdxf import recover

    if os.path.splitext(path)[1].lower() == ".dwg":
        from ezdxf.addons import odafc
        if not odafc.is_installed():
            raise ValueError("DWG 檔需要先安裝免費的「ODA File Converter」才能轉換；"
                             "或在 AutoCAD 等 CAD 軟體中「另存為 DXF」後再轉換。")
        return odafc.readfile(path)
    try:
        return ezdxf.readfile(path)
    except ezdxf.DXFStructureError:
        doc, _auditor = recover.readfile(path)   # 結構損毀時嘗試修復讀取
        return doc
    except UnicodeDecodeError:
        doc, _auditor = recover.readfile(path)
        return doc


def _has_cjk_text(doc) -> bool:
    containers = [doc.modelspace(), *[lay for lay in doc.layouts if not lay.is_modelspace],
                  *doc.blocks]
    for c in containers:
        for e in c.query(TEXT_TYPES):
            text = e.text if e.dxftype() == "MTEXT" else e.dxf.get("text", "")
            if text and _CJK_RE.search(text):
                return True
    return False


def _cjk_font() -> Optional[str]:
    from ezdxf.fonts import fonts
    for name in CJK_FONTS:
        if fonts.font_manager.has_font(name):
            return name
    return None


def _ensure_cjk_fonts(doc) -> Optional[str]:
    """圖面有中文時，把沒有中文字形的文字樣式改成中文字型；回傳使用的字型名稱。"""
    if not _has_cjk_text(doc):
        return None
    cjk = _cjk_font()
    if not cjk:
        return None
    for style in doc.styles:
        font = (style.dxf.get("font", "") or "").lower()
        if any(h in font for h in _CJK_FONT_HINT):
            continue
        style.dxf.font = cjk
        style.discard_xdata("ACAD")           # TrueType 字型族名稱存在 XDATA，會優先於 font 欄位
    return cjk


def _layouts_to_render(doc, which: str) -> list:
    def has_content(lay) -> bool:
        # 配置頁預設會有一個主視埠 (id=1)，不算內容
        return any(not (e.dxftype() == "VIEWPORT" and e.dxf.get("id", 0) == 1) for e in lay)

    msp = doc.modelspace()
    papers = [doc.layouts.get(n) for n in doc.layouts.names_in_taborder() if n.lower() != "model"]
    papers = [p for p in papers if has_content(p)]
    if which == "model":
        chosen = [msp]
    elif which == "paper":
        chosen = papers or [msp]
    elif which == "all":
        chosen = [msp, *papers]
    else:  # auto：有配置頁就用配置頁 (通常含圖框與比例)，否則用模型空間
        chosen = papers or [msp]
    chosen = [lay for lay in chosen if lay.is_modelspace or has_content(lay)]
    if not any(len(lay) for lay in chosen):
        raise ValueError("圖面中沒有任何可輸出的圖元。")
    return chosen


def _page_for(lay, bbox, page_size: str, orientation: str):
    from ezdxf.addons.drawing import layout

    w_c, h_c = (bbox.size.x, bbox.size.y) if bbox.has_data else (1.0, 1.0)
    content_landscape = w_c >= h_c

    if page_size == "auto" and not lay.is_modelspace and lay.dxf.get("paper_width", 0) > 0:
        page = layout.Page.from_dxf_layout(lay)      # 使用 CAD 中的配置頁紙張設定
        if orientation == "landscape" and page.is_portrait:
            page = page.to_landscape()
        elif orientation == "portrait" and page.is_landscape:
            page = page.to_portrait()
        return page

    landscape = content_landscape if orientation == "auto" else orientation == "landscape"
    margins = layout.Margins.all(MARGIN_MM)
    if page_size == "fit":
        long_side = FIT_LONG_SIDE_MM - 2 * MARGIN_MM
        ratio = min(w_c, h_c) / max(w_c, h_c, 1e-9)
        a, b = long_side, max(long_side * ratio, 10)
        cw, ch = (a, b) if content_landscape else (b, a)
        return layout.Page(cw + 2 * MARGIN_MM, ch + 2 * MARGIN_MM, layout.Units.mm, margins)

    w, h = PAPER_MM.get(page_size, PAPER_MM["A3"])
    if landscape:
        w, h = h, w
    return layout.Page(w, h, layout.Units.mm, margins)


def dxf_to_pdf(src: str, out_pdf: str, layouts: str = "auto", page_size: str = "auto",
               orientation: str = "auto", color: str = "color", background: str = "white",
               lineweights: bool = True,
               progress_cb: Optional[Callable[[dict], None]] = None) -> str:
    """把 DXF / DWG 轉為向量 PDF，每個配置頁 (或模型空間) 一頁。

    layouts:     auto | model | paper | all
    page_size:   auto (配置頁用 CAD 設定，模型空間用 A3) | fit (依圖面比例) | A4 | A3 | A2 | A1 | A0 | Letter
    orientation: auto | landscape | portrait
    color:       color | black (全部黑色) | gray (灰階)
    background:  white | black
    """
    from ezdxf.addons.drawing import Frontend, RenderContext, config, layout, pymupdf as dxf_pdf

    def report(cur: int, tot: int, msg: Optional[str] = None):
        if progress_cb:
            info = {"current": cur, "total": tot}
            if msg:
                info["message"] = msg
            progress_cb(info)

    report(0, 1, "  讀取圖檔…")
    doc = _load(src)
    font = _ensure_cjk_fonts(doc)
    if font:
        report(0, 1, f"  圖面含中文，使用中文字型 {font}")

    chosen = _layouts_to_render(doc, layouts)
    total = len(chosen)
    color_policy = {"color": config.ColorPolicy.COLOR, "black": config.ColorPolicy.BLACK,
                    "gray": config.ColorPolicy.MONOCHROME}[color]
    bg_policy = config.BackgroundPolicy.BLACK if background == "black" else config.BackgroundPolicy.WHITE
    if background == "black" and color == "black":
        color_policy = config.ColorPolicy.WHITE      # 黑底黑線看不見 → 單色時改白線
    cfg = config.Configuration(
        color_policy=color_policy, background_policy=bg_policy,
        lineweight_policy=(config.LineweightPolicy.ABSOLUTE if lineweights
                           else config.LineweightPolicy.RELATIVE_FIXED),
    )

    out = pymupdf.open()
    toc: List[Tuple[int, str, int]] = []
    try:
        for i, lay in enumerate(chosen):
            name = "模型空間" if lay.is_modelspace else lay.name
            report(i, total, f"  繪製：{name}")
            ctx = RenderContext(doc)
            backend = dxf_pdf.PyMuPdfBackend()
            Frontend(ctx, backend, config=cfg).draw_layout(lay, finalize=True)
            bbox = backend.player().bbox()
            if not bbox.has_data:
                continue
            page = _page_for(lay, bbox, page_size, orientation)
            data = backend.get_pdf_bytes(page, settings=layout.Settings(fit_page=True))
            with pymupdf.open(stream=data, filetype="pdf") as part:
                out.insert_pdf(part)
            toc.append((1, name, out.page_count))
        if out.page_count == 0:
            raise ValueError("圖面中沒有任何可輸出的圖元。")
        if len(toc) > 1:
            out.set_toc(toc)
        out.set_metadata({"title": os.path.splitext(os.path.basename(src))[0],
                          "creator": "PDF Workstation"})
        out.save(out_pdf, garbage=3, deflate=True)
    finally:
        out.close()
    report(total, total)
    return out_pdf
