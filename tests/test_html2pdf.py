"""HTML 轉 PDF：本機檔轉換、選項、取消、全離線 (拒絕網址、封鎖網頁中的外部資源)。"""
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


# ---------------------------------------------------------------- 全離線
@pytest.fixture
def counting_server():
    """本機 HTTP 伺服器，記錄收到的請求 (用來證明瀏覽器沒有對外連線)"""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"body{background:red}")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", hits
    srv.shutdown()


def test_remote_sources_rejected(tmp_path):
    assert H.is_remote("https://a.b") and H.is_remote("http://x") and not H.is_remote("C:/a.html")
    assert not H.is_remote("file:///C:/a.html")
    with pytest.raises(ValueError, match="不支援網址"):
        H.html_to_pdf("https://www.example.com", str(tmp_path / "x.pdf"))
    assert "--remote-allow-origins=*" not in H.OFFLINE_ARGS


@needs_browser
def test_external_resources_are_blocked(tmp_path, counting_server):
    base, hits = counting_server
    page = tmp_path / "ext.html"
    page.write_text(f"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="{base}/style.css"><script src="{base}/app.js"></script></head>
<body><h1>離線測試</h1><img src="{base}/logo.png"><iframe src="{base}/frame.html"></iframe>
<script>fetch("{base}/api").catch(()=>{{}}); new Image().src = "{base}/beacon.gif";</script></body></html>""",
                    encoding="utf-8")
    out = H.html_to_pdf(str(page), str(tmp_path / "ext.pdf"), wait_ms=1500)
    assert "離線測試" in all_text(out)
    assert hits == []                                     # 沒有任何一個外部資源被請求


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
