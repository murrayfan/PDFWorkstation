"""
HTML / 網頁轉 PDF：以本機 Microsoft Edge (或 Chrome) 的無頭模式算圖，透過 DevTools 協定列印。
- 不需額外安裝或打包瀏覽器引擎 (Windows 10/11 內建 Edge)
- 完整執行 JavaScript，可設定紙張、方向、邊界、背景、螢幕樣式、單頁長圖
- 純背景執行緒可用 (不依賴 Qt)
"""
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional

Progress = Optional[Callable[[Dict[str, Any]], None]]

_MM = 1 / 25.4
PAPER_INCH = {"A4": (210 * _MM, 297 * _MM), "A3": (297 * _MM, 420 * _MM), "Letter": (8.5, 11.0), "Legal": (8.5, 14.0)}
MARGIN_INCH = {"none": 0.0, "small": 0.25, "normal": 0.5, "large": 0.8}
LOAD_TIMEOUT = 45.0

_BROWSER_CANDIDATES = [
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
]


class BrowserNotFound(RuntimeError):
    def __init__(self):
        super().__init__("找不到 Microsoft Edge 或 Google Chrome，無法轉換網頁。請安裝其中一個瀏覽器後再試。")


def find_browser() -> str:
    env = os.environ.get("PDFMASTER_BROWSER")
    if env and os.path.isfile(env):
        return env
    for c in _BROWSER_CANDIDATES:
        p = os.path.expandvars(c)
        if "%" not in p and os.path.isfile(p):
            return p
    for name in ("msedge", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    raise BrowserNotFound()


def is_url(s: str) -> bool:
    return bool(re.match(r"^(https?|file)://", s.strip(), re.I))


def normalize_url(s: str) -> str:
    """使用者輸入的網址：補上 https://，去除前後空白"""
    s = s.strip()
    if not s:
        return s
    if not re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        s = "https://" + s
    return s


def url_to_filename(url: str) -> str:
    """https://www.example.com/news/a?id=1 → www.example.com_news_a.pdf"""
    p = urllib.parse.urlparse(url)
    if p.scheme == "file":
        return Path(urllib.parse.unquote(p.path)).stem + ".pdf"
    path = p.path.strip("/").replace("/", "_")
    path = re.sub(r"\.(html?|php|aspx?|jsp)$", "", path, flags=re.I)
    name = p.netloc + ("_" + path if path else "")
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("._") or "webpage"
    return name[:120] + ".pdf"


# ============================================================================
#  DevTools 協定
# ============================================================================

class _CDP:
    def __init__(self, ws_url: str, tick: Callable[[], None]):
        import websocket
        self.ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
        self._id = 0
        self.events = []
        self._tick = tick

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass

    def _recv(self, deadline: float) -> Optional[dict]:
        import websocket
        self.ws.settimeout(max(0.05, min(0.3, deadline - time.time())))
        try:
            return json.loads(self.ws.recv())
        except websocket.WebSocketTimeoutException:
            return None

    def send(self, method: str, params: Optional[dict] = None, timeout: float = 60.0) -> dict:
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._tick()
            msg = self._recv(deadline)
            if msg is None:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
        raise TimeoutError(method)

    def wait_event(self, name: str, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if any(e["method"] == name for e in self.events):
                return True
            self._tick()
            msg = self._recv(deadline)
            if msg and "method" in msg:
                self.events.append(msg)
        return any(e["method"] == name for e in self.events)

    def sleep(self, seconds: float):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self._tick()
            msg = self._recv(deadline)
            if msg and "method" in msg:
                self.events.append(msg)


class HeadlessBrowser:
    """啟動獨立設定檔的無頭瀏覽器；with 區塊結束時關閉並刪除暫存設定檔"""

    def __init__(self, tick: Callable[[], None] = lambda: None):
        self.exe = find_browser()
        self.tick = tick
        self.proc: Optional[subprocess.Popen] = None
        self.profile = tempfile.mkdtemp(prefix="pdfmaster_browser_")
        self.port = 0

    def __enter__(self):
        args = [
            self.exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-sync", "--hide-scrollbars", "--mute-audio",
            "--remote-allow-origins=*", "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
            "about:blank",
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        try:
            self._wait_port()
        except BaseException:            # 啟動中被取消 (__exit__ 不會被呼叫) → 自行清理
            self.__exit__(None, None, None)
            raise
        return self

    def _wait_port(self):
        port_file = os.path.join(self.profile, "DevToolsActivePort")
        deadline = time.time() + 20
        while time.time() < deadline:
            self.tick()
            if os.path.exists(port_file):
                try:
                    with open(port_file, encoding="utf-8") as f:
                        self.port = int(f.readline().strip())
                    break
                except (ValueError, OSError):
                    pass
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        if not self.port:
            raise RuntimeError("瀏覽器啟動失敗，請關閉其他 Edge / Chrome 視窗後再試一次。")

    def new_page(self) -> _CDP:
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(req, timeout=10) as r:
            info = json.loads(r.read().decode("utf-8"))
        return _CDP(info["webSocketDebuggerUrl"], self.tick)

    def __exit__(self, *exc):
        if self.proc and self.proc.poll() is None:
            if os.name == "nt":          # 連同 renderer / gpu 等子行程一起結束
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.proc.kill()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
        for _ in range(10):              # 瀏覽器子行程可能稍晚才釋放設定檔
            try:
                shutil.rmtree(self.profile)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.3)
        return False


# ============================================================================
#  轉換
# ============================================================================

def html_to_pdf(
    source: str,
    output_pdf: str,
    page_size: str = "A4",
    landscape: bool = False,
    margin: str = "normal",
    background: bool = True,
    single_page: bool = False,
    screen_media: bool = False,
    wait_ms: int = 1000,
    progress_cb: Progress = None,
) -> str:
    """source 可為網址或本機 .html 檔路徑"""
    url = source if is_url(source) else Path(os.path.abspath(source)).as_uri()
    pw, ph = PAPER_INCH.get(page_size, PAPER_INCH["A4"])
    if landscape:
        pw, ph = ph, pw
    m = MARGIN_INCH.get(margin, 0.5)
    step = [0]

    def report(msg: Optional[str] = None, advance: bool = False):
        if advance:
            step[0] += 1
        if progress_cb:
            info = {"current": min(step[0], 5), "total": 6}
            if msg:
                info["message"] = msg
            progress_cb(info)

    report("  啟動瀏覽器…")
    with HeadlessBrowser(tick=report) as browser:
        page = browser.new_page()
        try:
            page.send("Page.enable")
            if screen_media:
                page.send("Emulation.setEmulatedMedia", {"media": "screen"})
            content_w = round((pw - 2 * m) * 96)          # 依紙張可列印寬度排版 (CSS px)
            page.send("Emulation.setDeviceMetricsOverride",
                      {"width": content_w, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
            report("  載入網頁…", advance=True)
            nav = page.send("Page.navigate", {"url": url})
            if nav.get("errorText"):
                raise ValueError(f"無法開啟「{source}」（{nav['errorText']}），請確認網址與網路連線。")
            loaded = page.wait_event("Page.loadEventFired", LOAD_TIMEOUT)
            report(None if loaded else "  ⚠ 網頁載入逾時，將輸出目前已顯示的內容", advance=True)
            # 捲到底觸發延遲載入的圖片，再回到頂端
            page.send("Runtime.evaluate", {"expression": (
                "new Promise(r => { let y = 0; const h = () => document.documentElement.scrollHeight;"
                " const t = setInterval(() => { y += 800; window.scrollTo(0, y);"
                " if (y >= h()) { clearInterval(t); window.scrollTo(0, 0); r(true); } }, 60);"
                " setTimeout(() => { clearInterval(t); window.scrollTo(0, 0); r(false); }, 8000); })"),
                "awaitPromise": True}, timeout=15)
            page.sleep(max(wait_ms, 0) / 1000)
            report("  產生 PDF…", advance=True)
            params = {
                "landscape": False,                    # 已直接交換紙張寬高
                "printBackground": bool(background),
                "paperWidth": pw, "paperHeight": ph,
                "marginTop": m, "marginBottom": m, "marginLeft": m, "marginRight": m,
                "preferCSSPageSize": False,
                "displayHeaderFooter": False,
            }
            if single_page:
                h = page.send("Runtime.evaluate", {
                    "expression": "Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0)",
                    "returnByValue": True})["result"].get("value") or 1000
                # Chrome 的頁面高度上限約 200 英吋
                params["paperHeight"] = min(h / 96 * 1.01 + 2 * m, 200.0)
            data = page.send("Page.printToPDF", params, timeout=120)["data"]
        finally:
            page.close()
    with open(output_pdf, "wb") as f:
        f.write(base64.b64decode(data))
    if single_page:
        _drop_trailing_blank_pages(output_pdf)
    report(f"  已轉換：{os.path.basename(output_pdf)}", advance=True)
    return output_pdf


def _drop_trailing_blank_pages(path: str):
    """單頁長圖模式下，高度估算誤差可能多出一張空白頁"""
    import pymupdf
    doc = pymupdf.open(path)
    changed = False
    while len(doc) > 1:
        last = doc[-1]
        if last.get_text().strip() or last.get_images() or last.get_drawings():
            break
        doc.delete_page(-1)
        changed = True
    if changed:
        doc.save(path + ".tmp", garbage=3, deflate=True)
        doc.close()
        os.replace(path + ".tmp", path)
    else:
        doc.close()
