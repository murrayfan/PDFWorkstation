"""
HTML 轉 PDF：以本機 Microsoft Edge (或 Chrome) 的無頭模式算圖，透過 DevTools 協定列印。
- 只轉換本機 .html 檔，不接受網址 (本程式必須全離線)
- 雙層封鎖網路：
  1. 瀏覽器參數：所有連線導向不存在的 Proxy、DNS 一律解析失敗、關閉背景服務 / 元件更新 / 遙測
  2. 頁面層級：DevTools Network.setBlockedURLs 擋下 http / https / ws / ftp 等所有網路請求
  註：Edge 主程式可能仍透過 Windows 系統網路連到微軟 (如帳號服務)，這無法以參數完全阻擋。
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


# 頁面中一律封鎖的網路請求 (本機 file:// 與 data: 不受影響)
BLOCKED_URL_PATTERNS = ["http://*", "https://*", "ws://*", "wss://*", "ftp://*"]

# 封鎖網路與背景服務的瀏覽器參數
OFFLINE_ARGS = [
    "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",   # 所有連線導向不存在的 Proxy
    "--host-resolver-rules=MAP * ~NOTFOUND",                                    # DNS 一律解析失敗
    "--disable-background-networking", "--disable-component-update", "--disable-domain-reliability",
    "--disable-client-side-phishing-detection", "--disable-default-apps", "--no-pings", "--disable-quic",
    "--metrics-recording-only", "--no-service-autorun",
    "--disable-features=MediaRouter,DialMediaRouteProvider,OptimizationHints,Translate,"
    "msSmartScreenProtection,AutofillServerCommunication,CertificateTransparencyComponentUpdater",
]


def is_remote(s: str) -> bool:
    """網址 (非本機檔)：本程式不接受"""
    s = s.strip()
    return bool(re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I)) and not s.lower().startswith("file://")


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
            # 不加 --remote-allow-origins：本程式的連線不帶 Origin，一般網頁 (會帶 Origin) 無法連入除錯埠
            "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
            *OFFLINE_ARGS,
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
    """source 為本機 .html 檔路徑 (不接受網址)"""
    if is_remote(source):
        raise ValueError("本程式全離線運作，不支援網址轉換，請先把網頁另存為 .html 檔。")
    url = source if source.lower().startswith("file://") else Path(os.path.abspath(source)).as_uri()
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
            page.send("Network.enable")
            page.send("Network.setBlockedURLs", {"urls": BLOCKED_URL_PATTERNS})   # 擋下網頁中的外部資源
            if screen_media:
                page.send("Emulation.setEmulatedMedia", {"media": "screen"})
            content_w = round((pw - 2 * m) * 96)          # 依紙張可列印寬度排版 (CSS px)
            page.send("Emulation.setDeviceMetricsOverride",
                      {"width": content_w, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
            report("  載入網頁…", advance=True)
            nav = page.send("Page.navigate", {"url": url})
            if nav.get("errorText"):
                raise ValueError(f"無法開啟「{os.path.basename(source)}」（{nav['errorText']}）。")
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
