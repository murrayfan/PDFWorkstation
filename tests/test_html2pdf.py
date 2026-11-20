"""HTML 轉 PDF：網址處理、本機檔與 HTTP 網址轉換 (本機伺服器，不需網路)、選項、取消、頁面 UI。"""
import functools
import http.server
import os
import threading

import pymupdf
import pytest

from pdf_master import html2pdf as H

try:
    H.find_browser()
    HAS_BROWSER = True
except H.BrowserNotFound:
    HAS_BROWSER = False
needs_browser = pytest.mark.skipif(not HAS_BROWSER, reason="未安裝 Edge / Chrome")

HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
.hero{background:#2563eb;color:#fff;padding:40px} @media print{.screen-only{display:none}}</style></head>
<body><div class="hero"><h1>測試報表 Report</h1></div><div class="screen-only">SCREEN-ONLY</div>
<script>for(let i=1;i<=150;i++)document.write('<p>第 '+i+' 段 line '+i+'</p>')</script></body></html>"""


def all_text(path):
    return "".join(p.get_text() for p in pymupdf.open(path))


@pytest.fixture
def html_file(tmp_path):
    p = tmp_path / "report.html"
    p.write_text(HTML, encoding="utf-8")
    return str(p)


@pytest.fixture
def http_url(tmp_path):
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "index.html").write_text(HTML, encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path / "site"))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/index.html"
    srv.shutdown()


# ---------------------------------------------------------------- 網址處理
def test_url_helpers():
    assert H.normalize_url("  www.example.com/a ") == "https://www.example.com/a"
    assert H.normalize_url("http://x.org") == "http://x.org"
    assert H.is_url("https://a.b") and H.is_url("file:///C:/a.html") and not H.is_url("C:/a.html")
    assert H.url_to_filename("https://www.example.com/news/item.html?id=1") == "www.example.com_news_item.pdf"
    assert H.url_to_filename("https://example.com/") == "example.com.pdf"
    assert H.url_to_filename("https://a.com/x:y*z") == "a.com_x_y_z.pdf"


def test_browser_not_found(monkeypatch):
    monkeypatch.setattr(H, "_BROWSER_CANDIDATES", [])
    monkeypatch.setattr(H.shutil, "which", lambda name: None)
    monkeypatch.delenv("PDFMASTER_BROWSER", raising=False)
    with pytest.raises(H.BrowserNotFound, match="Edge"):
        H.find_browser()


# ---------------------------------------------------------------- 轉換
@needs_browser
def test_local_html_paged_with_print_css(tmp_path, html_file):
    out = H.html_to_pdf(html_file, str(tmp_path / "o.pdf"), wait_ms=0)
    doc = pymupdf.open(out)
    text = all_text(out)
    # Chrome 以整數 CSS px 決定紙張大小，A4 會是 595.5 x 842 pt
    assert len(doc) > 1 and abs(doc[0].rect.width - 595.3) < 1 and abs(doc[0].rect.height - 841.9) < 1
    assert "第 150 段" in text and "測試報表" in text           # JavaScript 產生的內容與中文
    assert "SCREEN-ONLY" not in text                            # 套用 @media print


@needs_browser
def test_options_single_page_screen_landscape(tmp_path, html_file):
    out = H.html_to_pdf(html_file, str(tmp_path / "long.pdf"), single_page=True, wait_ms=0)
    doc = pymupdf.open(out)
    assert len(doc) == 1 and doc[0].rect.height > 2000
    out = H.html_to_pdf(html_file, str(tmp_path / "land.pdf"), page_size="Letter", landscape=True,
                        screen_media=True, margin="none", wait_ms=0)
    doc = pymupdf.open(out)
    assert abs(doc[0].rect.width - 792) < 1 and abs(doc[0].rect.height - 612) < 1
    assert "SCREEN-ONLY" in all_text(out)


@needs_browser
def test_background_option(tmp_path, html_file):
    def blue_pixels(path):
        pix = pymupdf.open(path)[0].get_pixmap(dpi=20)
        s = pix.samples
        return sum(1 for i in range(0, len(s), 3) if s[i + 2] > 200 and s[i] < 80)
    with_bg = H.html_to_pdf(html_file, str(tmp_path / "bg.pdf"), wait_ms=0)
    no_bg = H.html_to_pdf(html_file, str(tmp_path / "nobg.pdf"), background=False, wait_ms=0)
    assert blue_pixels(with_bg) > 50 and blue_pixels(no_bg) == 0


@needs_browser
def test_http_url(tmp_path, http_url):
    out = H.html_to_pdf(http_url, str(tmp_path / "web.pdf"), wait_ms=0)
    assert "第 150 段" in all_text(out)


@needs_browser
def test_unreachable_url_friendly_error(tmp_path):
    with pytest.raises(ValueError, match="無法開啟"):
        H.html_to_pdf("http://127.0.0.1:9/", str(tmp_path / "x.pdf"), wait_ms=0)
    assert not os.path.exists(tmp_path / "x.pdf")


@needs_browser
def test_cancel_cleans_up_browser(tmp_path, html_file, monkeypatch):
    profiles = []
    orig = H.HeadlessBrowser.__init__

    def spy(self, *a, **k):
        orig(self, *a, **k)
        profiles.append(self)
    monkeypatch.setattr(H.HeadlessBrowser, "__init__", spy)

    class Stop(Exception):
        pass
    calls = []

    def cb(info):
        calls.append(info)
        if len(calls) > 3:
            raise Stop()
    with pytest.raises(Stop):
        H.html_to_pdf(html_file, str(tmp_path / "c.pdf"), progress_cb=cb)
    b = profiles[0]
    assert b.proc.poll() is not None and not os.path.exists(b.profile)


# ---------------------------------------------------------------- UI
def test_html_page_urls(tmp_path):
    from PySide6.QtWidgets import QApplication
    from pdf_master.html_page import HtmlPage
    from pdf_master.registry import TOOLS_BY_ID
    qapp = QApplication.instance() or QApplication([])
    page = HtmlPage(TOOLS_BY_ID["html2pdf"], lambda *_: None)
    try:
        page.url_edit.setText("example.com https://a.org/x,https://b.org/yhttps://c.org example.com")
        page.add_url_from_edit()
        assert page.input_files() == ["https://example.com", "https://a.org/x", "https://b.org/y", "https://c.org"]
        assert page.url_edit.text() == ""
        opts = page.option_values()
        assert opts["url_dir"].endswith("Downloads") or os.path.isdir(opts["url_dir"])
        assert opts["page_size"] == "A4" and opts["single_page"] is False
        assert page.validate() is None
    finally:
        page.deleteLater()
        qapp.processEvents()


@needs_browser
def test_url_goes_to_selected_output_dir(tmp_path, http_url):
    from PySide6.QtWidgets import QApplication
    from pdf_master.registry import TOOLS_BY_ID, default_options
    from pdf_master.worker import ToolWorker
    QApplication.instance() or QApplication([])
    out = tmp_path / "chosen"
    out.mkdir()
    opts = default_options(TOOLS_BY_ID["html2pdf"]) | {"url_dir": str(tmp_path / "downloads"), "wait": 0}
    w = ToolWorker(TOOLS_BY_ID["html2pdf"], [http_url], opts, out_dir=str(out))
    result = {}
    w.done.connect(result.update)
    w.run()
    assert not result["failures"] and os.path.dirname(result["outputs"][0]) == str(out)
