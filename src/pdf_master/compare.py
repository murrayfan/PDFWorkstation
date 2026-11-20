"""
比較兩份 PDF：
- 文字比對：先逐行、再於變動區塊內逐字 (中文逐字、英數逐詞) 比對，找出刪除 / 新增 / 修改
- 視覺比對：逐頁算圖後比較像素差異，適用於掃描檔、圖面等沒有文字層的文件
所有座標皆為「畫面上看到的」頁面座標 (已套用頁面旋轉)。
"""
import datetime
import difflib
import functools
import os
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

import pymupdf as fitz

from .pdf_tools import _CJK_FONTNAME, _cjk_font, _open_pdf

Progress = Optional[Callable[[Dict[str, Any]], None]]
Token = Tuple[str, int, fitz.Rect]          # (文字, 頁碼, 畫面座標框)

COLORS = {                                   # (r, g, b) 0~1
    "removed": (0.94, 0.27, 0.27),
    "added": (0.13, 0.70, 0.36),
    "changed": (0.96, 0.62, 0.04),
    "visual": (0.85, 0.15, 0.85),
}
REPORT_LIST_LIMIT = 300                      # 摘要頁最多列出的變更數
LABELS = {"removed": "刪除", "added": "新增", "changed": "修改", "visual": "外觀差異"}


# ============================================================================
#  文字擷取與斷詞
# ============================================================================

@functools.lru_cache(maxsize=8192)
def _is_word_char(c: str) -> bool:
    """英數字等「連續組成一個詞」的字元；中日韓文字、標點各自成為一個 token"""
    if c.isspace():
        return False
    if unicodedata.east_asian_width(c) in ("W", "F"):
        return False
    return c.isalnum() or c in "_'’.-%$@#&/"


def page_lines(page: "fitz.Page", pno: int) -> List[List[Token]]:
    """回傳該頁的文字行，每行為 token 清單 (逐字迴圈只用 tuple，token 完成時才建立 Rect 並轉成畫面座標)"""
    mat = page.rotation_matrix if page.rotation else None
    lines: List[List[Token]] = []
    data = page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE)

    def make(text, x0, y0, x1, y1):
        r = fitz.Rect(x0, y0, x1, y1)
        if mat is not None:
            r = r * mat
            r.normalize()
        core = text.rstrip(".-")       # "end." 與 "end" 視為相同
        return (core if core else text, pno, r)

    for block in data["blocks"]:
        for line in block.get("lines", []):
            toks: List[Token] = []
            word = ""
            wx0 = wy0 = wx1 = wy1 = 0.0
            for span in line["spans"]:
                for ch in span["chars"]:
                    c = ch["c"]
                    x0, y0, x1, y1 = ch["bbox"]
                    if c.isspace():
                        if word:
                            toks.append(make(word, wx0, wy0, wx1, wy1))
                            word = ""
                    elif _is_word_char(c):
                        if word:
                            word += c
                            wx0, wy0, wx1, wy1 = min(wx0, x0), min(wy0, y0), max(wx1, x1), max(wy1, y1)
                        else:
                            word, wx0, wy0, wx1, wy1 = c, x0, y0, x1, y1
                    else:
                        if word:
                            toks.append(make(word, wx0, wy0, wx1, wy1))
                            word = ""
                        toks.append(make(c, x0, y0, x1, y1))
            if word:
                toks.append(make(word, wx0, wy0, wx1, wy1))
            if toks:
                lines.append(toks)
    return lines


def doc_lines(doc: "fitz.Document", progress: Callable[[int], None] = lambda i: None) -> List[List[Token]]:
    out: List[List[Token]] = []
    for pno, page in enumerate(doc):
        out.extend(page_lines(page, pno))
        progress(pno)
    return out


def _join(tokens: List[Token]) -> str:
    """CJK 字元之間不加空白，英數詞之間加空白"""
    out = ""
    prev_word = False
    for t, _, _ in tokens:
        is_word = _is_word_char(t[0])
        if out and is_word and prev_word:
            out += " "
        out += t
        prev_word = is_word
    return out


def _merge_rects(tokens: List[Token]) -> List[Tuple[int, List[float]]]:
    """把同一行相鄰的 token 框合併，減少重疊的標示框"""
    merged: List[Tuple[int, fitz.Rect]] = []
    for _, pno, r in tokens:
        if merged:
            mp, mr = merged[-1]
            same_line = mp == pno and min(mr.y1, r.y1) - max(mr.y0, r.y0) > 0.5 * min(mr.height, r.height)
            if same_line and r.x0 - mr.x1 < max(r.height, 4) and r.x0 >= mr.x0 - 1:
                merged[-1] = (mp, mr | r)
                continue
        merged.append((pno, fitz.Rect(r)))
    return [(p, [r.x0, r.y0, r.x1, r.y1]) for p, r in merged]


# ============================================================================
#  文字比對
# ============================================================================

def diff_tokens(a: List[Token], b: List[Token]) -> List[Dict[str, Any]]:
    """逐 token 比對，回傳變更清單"""
    changes = []
    sm = difflib.SequenceMatcher(None, [t[0] for t in a], [t[0] for t in b], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        ta, tb = a[i1:i2], b[j1:j2]
        kind = {"replace": "changed", "delete": "removed", "insert": "added"}[op]
        # 沒有對應 token 的一側，以前後文所在頁作為定位頁
        a_anchor = (ta[0][1] if ta else (a[i1 - 1][1] if i1 > 0 else (a[0][1] if a else 0)))
        b_anchor = (tb[0][1] if tb else (b[j1 - 1][1] if j1 > 0 else (b[0][1] if b else 0)))
        changes.append({
            "type": kind, "a_text": _join(ta), "b_text": _join(tb),
            "a": _merge_rects(ta), "b": _merge_rects(tb),
            "a_page": a_anchor, "b_page": b_anchor,
        })
    return changes


def diff_lines(la: List[List[Token]], lb: List[List[Token]]) -> List[Dict[str, Any]]:
    """兩層比對：先找出不同的行區塊，再在區塊內逐字比對 (大文件也很快)"""
    key = lambda line: "".join(t[0] for t in line)
    sm = difflib.SequenceMatcher(None, [key(l) for l in la], [key(l) for l in lb], autojunk=False)
    changes = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        ta = [t for line in la[i1:i2] for t in line]
        tb = [t for line in lb[j1:j2] for t in line]
        block = diff_tokens(ta, tb)
        # 純新增 / 刪除區塊沒有對應的另一側 token，定位頁改用前後行
        for c in block:
            if not ta:
                c["a_page"] = la[i1 - 1][-1][1] if i1 > 0 else (la[0][0][1] if la else 0)
            if not tb:
                c["b_page"] = lb[j1 - 1][-1][1] if j1 > 0 else (lb[0][0][1] if lb else 0)
        changes.extend(block)
    return changes


# ============================================================================
#  視覺比對
# ============================================================================

def _gray(page: "fitz.Page", dpi: int):
    from PIL import Image
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def visual_regions(pa: "fitz.Page", pb: "fitz.Page", dpi: int = 60, cell: int = 6,
                   threshold: int = 48) -> List[Tuple[List[float], List[float]]]:
    """回傳差異區域 [(A 頁座標框, B 頁座標框)]；B 頁先縮放到與 A 相同尺寸再比較"""
    from PIL import ImageChops, ImageFilter
    ia = _gray(pa, dpi)
    ib = _gray(pb, dpi).resize(ia.size)
    diff = ImageChops.difference(ia, ib).point(lambda v: 255 if v > threshold else 0)
    diff = diff.filter(ImageFilter.MaxFilter(3))
    gw, gh = max(1, ia.width // cell), max(1, ia.height // cell)
    grid = diff.resize((gw, gh), resample=3)   # BOX 平均：有差異的格子 > 0
    g = grid.load()
    seen = [[False] * gw for _ in range(gh)]
    boxes = []
    for y in range(gh):
        for x in range(gw):
            if seen[y][x] or g[x, y] < 8:
                continue
            # 洪水填充 (8 方向，允許 1 格間隙) 合併相鄰差異格
            stack, x0, y0, x1, y1 = [(x, y)], x, y, x, y
            seen[y][x] = True
            while stack:
                cx, cy = stack.pop()
                x0, y0, x1, y1 = min(x0, cx), min(y0, cy), max(x1, cx), max(y1, cy)
                for dx in (-2, -1, 0, 1, 2):
                    for dy in (-2, -1, 0, 1, 2):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < gw and 0 <= ny < gh and not seen[ny][nx] and g[nx, ny] >= 8:
                            seen[ny][nx] = True
                            stack.append((nx, ny))
            boxes.append((x0, y0, x1 + 1, y1 + 1))
    sa = pa.rect.width / gw, pa.rect.height / gh
    sb = pb.rect.width / gw, pb.rect.height / gh
    out = []
    for x0, y0, x1, y1 in boxes:
        out.append(([x0 * sa[0], y0 * sa[1], x1 * sa[0], y1 * sa[1]],
                    [x0 * sb[0], y0 * sb[1], x1 * sb[0], y1 * sb[1]]))
    return out


# ============================================================================
#  主函式
# ============================================================================

def compare_pdfs(path_a: str, path_b: str, mode: str = "text", progress_cb: Progress = None) -> Dict[str, Any]:
    """
    回傳 {"mode", "a_pages": [(w, h)], "b_pages": [...], "changes": [...], "stats": {類型: 數量}}
    change = {"type", "a_text", "b_text", "a": [(頁, 框)], "b": [(頁, 框)], "a_page", "b_page"}
    """
    da, db = _open_pdf(path_a), _open_pdf(path_b)
    try:
        na, nb = len(da), len(db)
        total = na + nb if mode == "text" else max(na, nb)

        def tick(i):
            if progress_cb:
                progress_cb({"current": i + 1, "total": total + 1})

        if mode == "visual":
            changes = []
            for i in range(max(na, nb)):
                if i < na and i < nb:
                    for ra, rb in visual_regions(da[i], db[i]):
                        changes.append({"type": "visual", "a_text": f"第 {i + 1} 頁外觀不同", "b_text": "",
                                        "a": [(i, ra)], "b": [(i, rb)], "a_page": i, "b_page": i})
                elif i < na:
                    r = da[i].rect
                    changes.append({"type": "removed", "a_text": f"（整頁）原始第 {i + 1} 頁", "b_text": "",
                                    "a": [(i, [0, 0, r.width, r.height])], "b": [], "a_page": i, "b_page": nb - 1})
                else:
                    r = db[i].rect
                    changes.append({"type": "added", "a_text": "", "b_text": f"（整頁）修改後第 {i + 1} 頁",
                                    "a": [], "b": [(i, [0, 0, r.width, r.height])], "a_page": na - 1, "b_page": i})
                tick(i)
        else:
            la = doc_lines(da, tick)
            lb = doc_lines(db, lambda i: tick(na + i))
            if not la and not lb:
                raise ValueError("兩份 PDF 都沒有可擷取的文字（可能是掃描檔），請改用「視覺比對」。")
            changes = diff_lines(la, lb)
        stats = {k: sum(1 for c in changes if c["type"] == k) for k in COLORS}
        return {
            "mode": mode, "changes": changes, "stats": stats,
            "a_pages": [(p.rect.width, p.rect.height) for p in da],
            "b_pages": [(p.rect.width, p.rect.height) for p in db],
        }
    finally:
        da.close()
        db.close()


def summary_text(stats: Dict[str, int]) -> str:
    parts = [f"{LABELS[k]} {n} 處" for k, n in stats.items() if n]
    return "、".join(parts) if parts else "兩份文件內容相同"


def change_title(c: Dict[str, Any], limit: int = 60) -> str:
    def cut(s):
        s = " ".join(s.split())
        return s if len(s) <= limit else s[: limit - 1] + "…"
    if c["type"] == "changed":
        return f"{cut(c['a_text'])}  →  {cut(c['b_text'])}"
    return cut(c["a_text"] or c["b_text"])


# ============================================================================
#  比較報告 PDF
# ============================================================================

def _text(page, xy, s, size=10, color=(0.06, 0.09, 0.16)):
    page.insert_text(xy, s, fontname=_CJK_FONTNAME, fontsize=size, color=color)


def _fit(s: str, size: float, width: float) -> str:
    font = _cjk_font()
    if font.text_length(s, size) <= width:
        return s
    while s and font.text_length(s + "…", size) > width:
        s = s[:-1]
    return s + "…"


def _upright(doc: "fitz.Document") -> "fitz.Document":
    """複製一份並把 /Rotate 烘焙進內容 (show_pdf_page 遇到旋轉頁會縮小錯位)"""
    tmp = fitz.open()
    tmp.insert_pdf(doc)
    for page in tmp:
        if page.rotation:
            page.remove_rotation()
    return tmp


def compare_report(path_a: str, path_b: str, output_pdf: str, mode: str = "text",
                   progress_cb: Progress = None, result: Optional[Dict[str, Any]] = None) -> str:
    """產出比較報告：摘要頁 (變更清單) + 每頁左右並排並以顏色標示差異"""
    def sub_progress(info):
        if progress_cb and info.get("current") is not None:
            progress_cb({"current": info["current"] * 0.6 / info["total"], "total": 1})

    if result is None:
        result = compare_pdfs(path_a, path_b, mode, sub_progress)
    changes = result["changes"]
    name_a, name_b = os.path.basename(path_a), os.path.basename(path_b)
    oa, ob = _open_pdf(path_a), _open_pdf(path_b)
    da, db = _upright(oa), _upright(ob)
    oa.close()
    ob.close()
    out = fitz.open()
    font_buf = _cjk_font().buffer
    try:
        # ---- 摘要頁
        W, H, M = 595, 842, 48
        page = None
        y = 0

        def new_summary_page():
            nonlocal page, y
            page = out.new_page(width=W, height=H)
            page.insert_font(fontname=_CJK_FONTNAME, fontbuffer=font_buf)
            y = M

        new_summary_page()
        _text(page, (M, y + 14), "PDF 比較報告", 22)
        y += 44
        for label, value in (("原始版本 (A)", name_a), ("修改版本 (B)", name_b),
                             ("比較方式", "視覺外觀" if mode == "visual" else "文字內容"),
                             ("產生時間", datetime.datetime.now().strftime("%Y/%m/%d %H:%M")),
                             ("結果", summary_text(result["stats"]))):
            _text(page, (M, y), label, 10, (0.39, 0.45, 0.55))
            _text(page, (M + 90, y), _fit(value, 10, W - 2 * M - 90), 10)
            y += 18
        y += 6
        x = M
        for k in ("removed", "added", "changed", "visual"):
            if k == "visual" and mode != "visual":
                continue
            page.draw_rect(fitz.Rect(x, y - 9, x + 14, y + 3), color=None, fill=COLORS[k], fill_opacity=0.45)
            _text(page, (x + 18, y), LABELS[k], 9)
            x += 70
        y += 22
        page.draw_line((M, y), (W - M, y), color=(0.89, 0.91, 0.94))
        y += 18
        for n, c in enumerate(changes[:REPORT_LIST_LIMIT], start=1):
            if y > H - M:
                new_summary_page()
            pa, pb = c["a_page"] + 1, c["b_page"] + 1
            _text(page, (M, y), f"{n}.", 9, (0.39, 0.45, 0.55))
            page.draw_rect(fitz.Rect(M + 26, y - 8, M + 60, y + 3), color=None, fill=COLORS[c["type"]], fill_opacity=0.35)
            _text(page, (M + 29, y), LABELS[c["type"]], 8)
            _text(page, (M + 66, y), f"A{pa}/B{pb}", 8, (0.39, 0.45, 0.55))
            _text(page, (M + 112, y), _fit(change_title(c, 200), 9, W - 2 * M - 112), 9)
            y += 16
        if len(changes) > REPORT_LIST_LIMIT:
            if y > H - M:
                new_summary_page()
            _text(page, (M, y + 4), f"… 以及其他 {len(changes) - REPORT_LIST_LIMIT} 處變更（請參考後續並排頁面中的標示）", 9,
                  (0.39, 0.45, 0.55))
        if not changes:
            _text(page, (M, y), "沒有發現差異。", 11)

        # ---- 並排頁
        a_marks: Dict[int, List] = {}
        b_marks: Dict[int, List] = {}
        for c in changes:
            for p, r in c["a"]:
                a_marks.setdefault(p, []).append((r, COLORS[c["type"]]))
            for p, r in c["b"]:
                b_marks.setdefault(p, []).append((r, COLORS[c["type"]]))
        n_pairs = max(len(da), len(db))
        gap, head = 24, 28
        for i in range(n_pairs):
            wa, ha = (da[i].rect.width, da[i].rect.height) if i < len(da) else (0, 0)
            wb, hb = (db[i].rect.width, db[i].rect.height) if i < len(db) else (0, 0)
            ref_w = wa or wb
            pw = (wa or wb) + gap + (wb or wa) + 2 * 16
            ph = max(ha, hb) + head + 16
            pg = out.new_page(width=pw, height=ph)
            pg.insert_font(fontname=_CJK_FONTNAME, fontbuffer=font_buf)
            for side, doc, w, h, x0, marks, name, tag in (
                ("A", da, wa, ha, 16, a_marks, name_a, "原始"),
                ("B", db, wb, hb, 16 + ref_w + gap, b_marks, name_b, "修改"),
            ):
                _text(pg, (x0, 18), _fit(f"{tag} ({side})：{name}　第 {i + 1} 頁", 9, (w or ref_w)), 9, (0.2, 0.25, 0.33))
                if not w:
                    box = fitz.Rect(x0, head, x0 + ref_w, head + max(ha, hb))
                    pg.draw_rect(box, color=(0.8, 0.84, 0.88), dashes="[4] 0")
                    _text(pg, (box.x0 + 20, box.y0 + 40), "（此版本沒有這一頁）", 11, (0.58, 0.64, 0.72))
                    continue
                target = fitz.Rect(x0, head, x0 + w, head + h)
                pg.show_pdf_page(target, doc, i)
                pg.draw_rect(target, color=(0.8, 0.84, 0.88), width=0.6)
                # 同色標示框合併成一個 Shape 一次寫入 (逐一 draw_rect 在差異很多時非常慢)
                by_color: Dict[tuple, List] = {}
                for r, col in marks.get(i, []):
                    by_color.setdefault(col, []).append(r)
                for col, rects in by_color.items():
                    shape = pg.new_shape()
                    for r in rects:
                        shape.draw_rect(fitz.Rect(r) + (x0 - 1, head - 1, x0 + 1, head + 1))
                    shape.finish(color=col, fill=col, fill_opacity=0.28, stroke_opacity=0.9, width=0.8)
                    shape.commit()
            if progress_cb:
                progress_cb({"current": 0.6 + 0.4 * (i + 1) / n_pairs, "total": 1})
        out.subset_fonts()
        out.save(output_pdf, garbage=3, deflate=True)
    finally:
        out.close()
        da.close()
        db.close()
    if progress_cb:
        progress_cb({"current": 1, "total": 1, "message": f"  比較結果：{summary_text(result['stats'])}"})
    return output_pdf
