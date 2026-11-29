"""
工具註冊表：每個工具以宣告方式描述 (名稱、分類、接受的副檔名、選項、執行函式)。
UI 頁面與背景任務皆由此自動產生；新增工具只需在 TOOLS 加一筆。

執行函式簽章：
- 一般工具 (combine=False)：run(job, src) -> str | list[str]，每個輸入檔各呼叫一次
- 合併類 (combine=True)   ：run(job, files) -> str，所有輸入檔一次處理，輸出到 job.target
"""
import os
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional, Sequence, Tuple

from . import compare as C
from . import dxf2pdf as D
from . import ocr as O
from . import html2pdf as H
from .jobs import Job, unique_path
from .pdf_tools import PDFMasterTools as T, parse_page_range

PDF = [".pdf"]
IMAGES = [".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"]


# ---------------------------------------------------------------- 選項型別
@dataclass
class Choice:
    key: str
    label: str
    choices: Sequence[Tuple[str, Any]]          # (顯示文字, 值)，第一個為預設
    enabled_when: Optional[Tuple[str, Any]] = None


@dataclass
class Text:
    key: str
    label: str
    default: str = ""
    placeholder: str = ""
    password: bool = False
    required: bool = False                       # 空白時阻止執行並提示
    enabled_when: Optional[Tuple[str, Any]] = None


@dataclass
class Check:
    key: str
    label: str
    default: bool = True
    enabled_when: Optional[Tuple[str, Any]] = None


Option = Any  # Choice | Text | Check


@dataclass
class Tool:
    id: str
    name: str
    icon: str
    category: str
    description: str
    exts: List[str]
    action: str
    run: Callable[..., Any]
    options: List[Option] = field(default_factory=list)
    combine: bool = False
    default_output: str = ""                     # 合併類工具的預設檔名
    min_files: int = 1
    reorderable: bool = False
    tip: str = ""
    page: str = ""                               # 非空 = 使用自訂頁面 (例："organize")，不用自動產生的檔案清單頁


CATEGORIES = [
    ("organize", "整理 PDF"),
    ("optimize", "最佳化"),
    ("to_pdf", "轉為 PDF"),
    ("from_pdf", "從 PDF 轉出"),
    ("edit", "編輯 PDF"),
    ("security", "安全性"),
]

PAGE_RANGE_HINT = "例如：1-3, 5, 8-10"


# ---------------------------------------------------------------- 執行函式
def _merge(job: Job, files):
    return T.merge_pdfs(files, job.target, progress_cb=job.progress)


def _organize(job: Job, files):
    return T.organize_pdf(job.opt("pages"), job.target, progress_cb=job.progress)


def _compare(job: Job, files):
    return C.compare_report(files[0], files[1], job.target, mode=job.opt("mode", "text"), progress_cb=job.progress)


def _html(job: Job, src):
    if H.is_url(src):
        # 網址沒有「原始資料夾」：未指定輸出資料夾時存到「下載」
        out_dir = job.out_dir or job.opt("url_dir") or os.path.expanduser("~")
        os.makedirs(out_dir, exist_ok=True)
        out = unique_path(os.path.join(out_dir, H.url_to_filename(src)))
    else:
        out = job.output_file(src, "", ".pdf")
    return H.html_to_pdf(
        src, out, page_size=job.opt("page_size", "A4"), landscape=job.opt("orientation") == "landscape",
        margin=job.opt("margin", "normal"), background=job.opt("background", True),
        single_page=job.opt("single_page", False), screen_media=job.opt("screen_media", False),
        wait_ms=job.opt("wait", 1000), progress_cb=job.progress)


def _dxf(job: Job, src):
    return D.dxf_to_pdf(
        src, job.output_file(src, "", ".pdf"), layouts=job.opt("layouts", "auto"),
        page_size=job.opt("page_size", "auto"), orientation=job.opt("orientation", "auto"),
        color=job.opt("color", "color"), background=job.opt("background", "white"),
        lineweights=job.opt("lineweights", True), progress_cb=job.progress)


def _ocr(job: Job, src):
    output = job.opt("output", "pdf")
    out_pdf = job.output_file(src, "_ocr", ".pdf") if output in ("pdf", "both") else None
    out_txt = job.output_file(src, "_ocr", ".txt") if output in ("txt", "both") else None
    return O.ocr_pdf(src, out_pdf, out_txt, lang=job.opt("lang", "auto"), quality=job.opt("quality", "standard"),
                     pages_mode=job.opt("pages_mode", "auto"), progress_cb=job.progress)


def _ocr_language_choices():
    """Windows 已安裝的 OCR 語言 (啟動時偵測一次)"""
    return [("自動（優先使用中文，同時辨識英文）", "auto")] + [(name, tag) for tag, name in O.available_languages()]


def _split(job: Job, src):
    total = T.page_count(src)
    mode = job.opt("mode")
    if mode == "every":
        groups = [[p] for p in range(1, total + 1)]
    elif mode == "chunks":
        n = int(job.opt("chunk"))
        groups = [list(range(s, min(s + n, total + 1))) for s in range(1, total + 1, n)]
    else:
        groups = []
        for part in job.opt("ranges", "").replace("，", ",").split(","):
            pages = parse_page_range(part, total)
            if pages:
                groups.append(pages)
        if not groups:
            raise ValueError(f"頁碼範圍無效或超出範圍（此檔共 {total} 頁）。")
    out_dir = job.output_folder(src, "_split")
    return T.split_into_groups(src, out_dir, groups, progress_cb=job.progress)


def _office(func):
    def run(job: Job, src):
        return func(src, job.output_file(src, "", ".pdf"), progress_cb=job.progress)
    return run


def _excel(job: Job, src):
    return T.excel_to_pdf(
        src, output_dir=job._dir_for(src),
        orientation=job.opt("orientation"), fit_to_page_wide=job.opt("fit_wide"),
        no_wrap=job.opt("no_wrap", True), font_scale=job.opt("font_scale"), show_gridlines=job.opt("gridlines"),
        engine=job.opt("engine", "auto"), include_hidden=job.opt("include_hidden", False),
        progress_cb=job.progress,
    )


def _images(job: Job, files):
    return T.images_to_pdf(files, job.target, page_size=job.opt("page_size"),
                           margin=job.opt("margin"), progress_cb=job.progress)


def _pdf_to_images(job: Job, src):
    fmt = job.opt("format")
    return T.pdf_to_images(src, job.output_folder(src, f"_{fmt}"), img_format=fmt,
                           dpi=job.opt("dpi"), progress_cb=job.progress)


def _simple(func, suffix, ext=".pdf", **fixed):
    """func(src, out, **options, progress_cb) 形式的工具"""
    def run(job: Job, src):
        kwargs = {k: job.opt(v) for k, v in fixed.items()}
        return func(src, job.output_file(src, suffix, ext), progress_cb=job.progress, **kwargs)
    return run


# ---------------------------------------------------------------- 工具清單
TOOLS: List[Tool] = [
    # ---- 整理 PDF
    Tool("merge", "合併 PDF", "🔗", "organize", "依清單順序把多個 PDF 合併成一份。",
         PDF, "合併 PDF", _merge, combine=True, default_output="merged.pdf",
         min_files=2, reorderable=True, tip="可直接拖曳清單項目調整合併順序。"),
    Tool("organize", "整理頁面", "🗂️", "organize", "以縮圖拖曳排序、旋轉、刪除頁面或插入空白頁，可同時整理多個 PDF。",
         PDF, "儲存 PDF", _organize, combine=True, default_output="organized.pdf", page="organize"),
    Tool("split", "分割 PDF", "✂️", "organize", "把 PDF 拆成多個檔案：每頁一檔、依範圍或每 N 頁一檔。",
         PDF, "分割 PDF", _split, options=[
             Choice("mode", "分割方式", [("依範圍分組（每個範圍一個檔案）", "ranges"),
                                     ("每頁拆成獨立檔案", "every"), ("每 N 頁一個檔案", "chunks")]),
             Text("ranges", "範圍", placeholder="例如：1-3, 4-6, 7  → 輸出 3 個檔案",
                  required=True, enabled_when=("mode", "ranges")),
             Choice("chunk", "每幾頁", [("2 頁", 2), ("3 頁", 3), ("5 頁", 5), ("10 頁", 10), ("20 頁", 20)],
                    enabled_when=("mode", "chunks")),
         ]),
    Tool("remove_pages", "移除頁面", "🗑️", "organize", "刪除指定的頁面，其餘頁面另存新檔。",
         PDF, "移除頁面", _simple(T.remove_pages, "_removed", page_range="pages"), options=[
             Text("pages", "要刪除的頁碼", placeholder=PAGE_RANGE_HINT, required=True)]),
    Tool("extract_pages", "擷取頁面", "📑", "organize", "只保留指定的頁面，輸出成新的 PDF。",
         PDF, "擷取頁面", _simple(T.extract_pages, "_extracted", page_range="pages"), options=[
             Text("pages", "要保留的頁碼", placeholder=PAGE_RANGE_HINT, required=True)]),

    # ---- 最佳化
    Tool("compress", "壓縮 PDF", "🗜️", "optimize", "降低圖片解析度並重新壓縮，縮小檔案以利 Email 傳送。",
         PDF, "壓縮 PDF", _simple(T.compress_pdf, "_compressed", level="level"), options=[
             Choice("level", "壓縮程度", [("推薦（品質與大小兼顧）", "recommended"),
                                      ("低壓縮（高畫質）", "low"), ("極限壓縮（檔案最小）", "extreme")])],
         tip="壓縮效果主要來自圖片；純文字 PDF 縮小幅度有限，若結果沒有變小會保留原始內容。"),
    Tool("ocr", "OCR 文字辨識", "🔍", "optimize", "把掃描檔或圖片中的文字辨識出來，轉成可搜尋、可複製文字的 PDF，或輸出文字檔。",
         PDF + IMAGES, "開始辨識", _ocr, options=[
             Choice("output", "輸出格式", [("可搜尋 PDF（外觀不變，可搜尋與複製文字）", "pdf"),
                                         ("可搜尋 PDF + 文字檔 (.txt)", "both"), ("只輸出文字檔 (.txt)", "txt")]),
             Choice("lang", "辨識語言", _ocr_language_choices()),
             Choice("quality", "辨識精細度", [("標準（300 DPI）", "standard"), ("高（400 DPI，小字較準確，較慢）", "high"),
                                            ("快速（200 DPI）", "fast")]),
             Choice("pages_mode", "辨識範圍", [("自動（只辨識沒有文字的頁面）", "auto"), ("所有頁面", "all")]),
         ], tip="使用 Windows 內建的 OCR 引擎，在本機辨識、不需另外安裝；辨識語言取決於 Windows 已安裝的語言。"
                "原稿越清晰（建議 300 DPI 掃描）辨識越準確。"),
    Tool("repair", "修復 PDF", "🩹", "optimize", "重建損毀或無法開啟的 PDF 結構。",
         PDF, "修復 PDF", _simple(T.repair_pdf, "_repaired")),

    # ---- 轉為 PDF
    Tool("img2pdf", "圖片轉 PDF", "🖼️", "to_pdf", "把多張照片或掃描圖依序合併成一份 PDF，自動依 EXIF 轉正。",
         IMAGES, "轉換為 PDF", _images, combine=True, default_output="images.pdf", reorderable=True,
         options=[
             Choice("page_size", "頁面大小", [("A4（自動直 / 橫向）", "A4"), ("原始圖片尺寸", "original"),
                                          ("Letter", "Letter")]),
             Choice("margin", "邊界", [("無", 0), ("小", 20), ("大", 40)],
                    enabled_when=("page_size", "!original")),
         ]),
    Tool("word2pdf", "Word 轉 PDF", "📄", "to_pdf", "以本機 Microsoft Word 轉換，版面與原檔一致。",
         [".docx", ".doc"], "轉換為 PDF", _office(T.word_to_pdf), tip="需要安裝 Microsoft Word。"),
    Tool("ppt2pdf", "PowerPoint 轉 PDF", "📽️", "to_pdf", "以本機 Microsoft PowerPoint 轉換投影片。",
         [".pptx", ".ppt"], "轉換為 PDF", _office(T.ppt_to_pdf), tip="需要安裝 Microsoft PowerPoint。"),
    Tool("html2pdf", "HTML 轉 PDF", "🌐", "to_pdf", "把網頁網址或 .html 檔轉成 PDF，完整顯示 JavaScript 動態內容。",
         [".html", ".htm", ".mhtml", ".mht"], "轉換為 PDF", _html, page="html", options=[
             Choice("page_size", "紙張", [("A4", "A4"), ("Letter", "Letter"), ("A3", "A3"), ("Legal", "Legal")]),
             Choice("orientation", "方向", [("直向", "portrait"), ("橫向", "landscape")]),
             Choice("margin", "邊界", [("標準", "normal"), ("小", "small"), ("無", "none"), ("大", "large")]),
             Choice("wait", "等待網頁載入", [("1 秒", 1000), ("3 秒（動態內容較多）", 3000), ("5 秒", 5000),
                                         ("不等待", 0)]),
             Check("background", "列印背景顏色與圖片"),
             Check("screen_media", "使用螢幕顯示樣式（與瀏覽器畫面一致，不套用列印樣式）", default=False),
             Check("single_page", "整頁輸出成一張長頁面（不分頁）", default=False),
         ], tip="使用本機 Microsoft Edge（Windows 內建）轉換，不需另外安裝；需要登入才能瀏覽的網頁無法轉換。"),
    Tool("excel2pdf", "Excel 轉 PDF", "📊", "to_pdf", "每個工作表各輸出一份 PDF；未安裝 Excel 時使用內建引擎。",
         [".xlsx", ".xlsm", ".xls"], "轉換為 PDF", _excel, options=[
             Choice("orientation", "紙張方向", [("自動（寬表格橫向）", "auto"), ("橫向", "landscape"),
                                            ("直向", "portrait")]),
             Choice("font_scale", "字體大小", [("標準 100%", 1.0), ("較大 120%", 1.2), ("特大 140%", 1.4),
                                           ("緊湊 85%", 0.85)]),
             Choice("engine", "轉換引擎", [("自動偵測（有 Excel 就用 Excel，否則用內建引擎）", "auto"),
                                         ("Microsoft Excel（版面與 Excel 列印完全一致）", "com"),
                                         ("內建引擎（不需安裝 Office）", "builtin")]),
             Check("fit_wide", "符合 1 頁寬（所有欄位縮放到一頁寬，不會被切到下一頁）"),
             Check("no_wrap", "防折行（儲存格文字不自動換行）"),
             Check("gridlines", "保留格線"),
             Check("include_hidden", "包含隱藏的工作表", default=False),
         ], tip=".xls 舊格式需要安裝 Microsoft Excel；「符合 1 頁寬」只在使用 Microsoft Excel 引擎時生效。"),
    Tool("dxf2pdf", "CAD 轉 PDF", "📐", "to_pdf", "把 DXF 工程圖轉成向量 PDF，線條可無限放大，保留圖層、顏色與中文。",
         [".dxf", ".dwg"], "轉換為 PDF", _dxf, options=[
             Choice("layouts", "輸出範圍", [("自動（有配置頁就用配置頁，否則用模型空間）", "auto"),
                                         ("只輸出模型空間", "model"), ("所有配置頁", "paper"),
                                         ("模型空間 + 所有配置頁", "all")]),
             Choice("page_size", "紙張", [("自動（配置頁依 CAD 設定，模型空間用 A3）", "auto"),
                                        ("依圖面比例（不留多餘空白）", "fit"), ("A4", "A4"), ("A3", "A3"),
                                        ("A2", "A2"), ("A1", "A1"), ("A0", "A0")]),
             Choice("orientation", "方向", [("自動（依圖面寬高）", "auto"), ("橫向", "landscape"),
                                          ("直向", "portrait")], enabled_when=("page_size", "!fit")),
             Choice("color", "顏色", [("彩色（與 CAD 相同）", "color"), ("黑白（所有線條印成黑色）", "black"),
                                    ("灰階", "gray")]),
             Choice("background", "背景", [("白色（適合列印）", "white"), ("黑色（與 CAD 畫面相同）", "black")]),
             Check("lineweights", "套用 CAD 線寬（取消則全部使用細線）"),
         ], tip="DWG 檔需安裝免費的 ODA File Converter，或在 CAD 中「另存為 DXF」；多個配置頁會合併成一份 PDF，每頁一個配置。"),

    # ---- 從 PDF 轉出
    Tool("pdf2img", "PDF 轉圖片", "🏞️", "from_pdf", "每一頁輸出為一張 JPG 或 PNG 圖片。",
         PDF, "轉換為圖片", _pdf_to_images, options=[
             Choice("format", "格式", [("JPG（檔案較小）", "jpg"), ("PNG（無損）", "png")]),
             Choice("dpi", "解析度", [("150 DPI（螢幕瀏覽）", 150), ("200 DPI（清晰）", 200),
                                    ("300 DPI（印刷）", 300)]),
         ]),
    Tool("pdf2word", "PDF 轉 Word", "📝", "from_pdf", "轉為可編輯的 .docx，保留段落、表格與圖片。",
         PDF, "轉換為 Word", _simple(T.pdf_to_word, "", ".docx"),
         tip="掃描影像型 PDF 沒有文字層，轉出後會是圖片而非可編輯文字。"),
    Tool("pdf2ppt", "PDF 轉 PowerPoint", "📽️", "from_pdf", "每頁轉為一張投影片，版面與原檔完全一致。",
         PDF, "轉換為 PowerPoint", _simple(T.pdf_to_pptx, "", ".pptx"),
         tip="投影片內容為高解析度圖片，文字無法直接編輯。"),
    Tool("pdf2excel", "PDF 轉 Excel", "📈", "from_pdf", "偵測 PDF 中的表格，每個表格輸出為一個工作表。",
         PDF, "轉換為 Excel", _simple(T.pdf_to_excel, "", ".xlsx"),
         tip="適用於有文字層的表格；找不到表格時會改為逐頁輸出文字。"),

    # ---- 編輯
    Tool("rotate", "旋轉 PDF", "🔄", "edit", "旋轉所有頁面，修正掃描方向錯誤的文件。",
         PDF, "旋轉 PDF", _simple(T.rotate_pdf, "_rotated", angle="angle"), options=[
             Choice("angle", "方向", [("順時針 90°", 90), ("逆時針 90°", 270), ("180°", 180)])]),
    Tool("page_numbers", "加入頁碼", "🔢", "edit", "在每頁底部置中加上頁碼。",
         PDF, "加入頁碼", _simple(T.add_page_numbers, "_numbered", style="style"), options=[
             Choice("style", "樣式", [("1 / 10", "number_total"), ("第 1 頁", "simple")])]),
    Tool("watermark", "加入浮水印", "💧", "edit", "在每頁中央加上半透明斜向文字浮水印。",
         PDF, "加入浮水印", _simple(T.add_watermark, "_watermarked", text="text", opacity="opacity",
                                    rotation="rotation"), options=[
             Text("text", "浮水印文字", default="機密文件 CONFIDENTIAL", required=True),
             Choice("opacity", "透明度", [("淡 (25%)", 0.25), ("中 (40%)", 0.4), ("深 (60%)", 0.6)]),
             Choice("rotation", "角度", [("斜向 45°", 45), ("水平", 0), ("斜向 -45°", -45)]),
         ]),
    Tool("crop", "裁切 PDF", "🔲", "edit", "裁掉頁面周圍的空白或固定邊距。",
         PDF, "裁切 PDF", _simple(T.crop_pdf, "_cropped", mode="mode", margin_mm="margin"), options=[
             Choice("mode", "方式", [("自動裁掉空白", "auto"), ("四邊裁掉固定邊距", "margin")]),
             Choice("margin", "保留 / 裁掉 (mm)", [("5 mm", 5), ("10 mm", 10), ("15 mm", 15), ("20 mm", 20)]),
         ], tip="自動模式下為內容四周保留的留白；固定模式下為四邊各裁掉的寬度。"),

    # ---- 安全性
    Tool("sign", "簽署 PDF", "✍️", "security", "手寫、打字或上傳簽名，拖曳到頁面上的任意位置，也可加入日期與文字。",
         PDF, "簽署並儲存", _simple(T.sign_pdf, "_signed", placements="placements"), page="sign"),
    Tool("compare", "比較 PDF", "🆚", "security", "左右並排比較兩個版本，標示新增、刪除與修改的文字或外觀差異。",
         PDF, "匯出比較報告 PDF", _compare, combine=True, default_output="compare_report.pdf",
         min_files=2, page="compare"),
    Tool("protect", "加密 PDF", "🔒", "security", "以 AES-256 加上開啟密碼。",
         PDF, "加密 PDF", _simple(T.protect_pdf, "_protected", password="password"), options=[
             Text("password", "密碼", password=True, required=True)]),
    Tool("unlock", "解除密碼", "🔓", "security", "輸入正確密碼後移除 PDF 的密碼保護。",
         PDF, "解除密碼", _simple(T.unlock_pdf, "_unlocked", password="password"), options=[
             Text("password", "目前的密碼", password=True, required=True)]),
    Tool("redact", "塗黑遮蔽", "⬛", "security", "永久移除並塗黑指定文字 (如身分證號、姓名)，無法復原。",
         PDF, "塗黑遮蔽", _simple(T.redact_pdf, "_redacted", keywords="keywords"), options=[
             Text("keywords", "要塗黑的文字", placeholder="多個以逗號分隔，例如：王小明, A123456789",
                  required=True)],
         tip="只能找到 PDF 中的文字；掃描影像中的字需先 OCR。"),
]

TOOLS_BY_ID = {t.id: t for t in TOOLS}


def default_options(tool: Tool) -> dict:
    """各選項的預設值 (測試與程式化呼叫使用)"""
    out = {}
    for o in tool.options:
        if isinstance(o, Choice):
            out[o.key] = o.choices[0][1]
        elif isinstance(o, Check):
            out[o.key] = o.default
        else:
            out[o.key] = o.default
    return out


def option_enabled(opt: Option, values: dict) -> bool:
    """enabled_when=("key", value) 或 ("key", "!value") 表示「不等於」"""
    if not opt.enabled_when:
        return True
    key, val = opt.enabled_when
    if isinstance(val, str) and val.startswith("!"):
        return values.get(key) != val[1:]
    return values.get(key) == val
