"""透過 UI 實際使用的 ToolWorker，以預設選項端對端執行註冊表中的每一個工具。"""
import os

import pymupdf
import pytest

from pdf_master.registry import TOOLS, TOOLS_BY_ID, default_options
from pdf_master.worker import ToolWorker

# 需要本機 Microsoft Office 的工具 (CI / 未安裝 Office 時略過)
OFFICE_TOOLS = {"word2pdf", "ppt2pdf"}


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def run_worker(tool, files, options=None, target=None):
    w = ToolWorker(tool, files, options if options is not None else default_options(tool), target=target)
    result = {}
    w.done.connect(result.update)
    w.run()  # 同步執行
    return result


@pytest.fixture
def inputs(tmp_path, pdf5, png, sample_xlsx):
    html = tmp_path / "page.html"
    html.write_text("<html><body><h1>Hello 網頁</h1></body></html>", encoding="utf-8")
    import ezdxf
    dxf = tmp_path / "plan.dxf"
    cad = ezdxf.new()
    cad.modelspace().add_line((0, 0), (100, 50))
    cad.saveas(dxf)
    return {".pdf": pdf5, ".png": png, ".xlsx": sample_xlsx, ".html": str(html), ".dxf": str(dxf),
            "dir": tmp_path}


# 必填文字選項的測試值
FILL = {"ranges": "1-2, 3", "pages": "2", "password": "pw", "keywords": "hello"}


@pytest.mark.parametrize("tool", [t for t in TOOLS if t.id not in OFFICE_TOOLS], ids=lambda t: t.id)
def test_every_tool_runs(qapp, inputs, tool):
    ext = next(e for e in tool.exts if e in inputs)
    files = [inputs[ext]] * max(tool.min_files, 1)
    opts = default_options(tool)
    for k in opts:
        if k in FILL and not opts[k]:
            opts[k] = FILL[k]
    if tool.id == "organize":   # 頁面清單由整理頁面 UI 提供
        opts["pages"] = [{"src": files[0], "page": 2, "rotate": 90}, {"src": files[0], "page": 0, "rotate": 0}]
    if tool.id == "ocr":
        from pdf_master.ocr import available_languages
        if not available_languages():
            pytest.skip("這台電腦沒有 Windows OCR 語言")
        opts["pages_mode"] = "all"      # 測試用 PDF 本身已有文字
    if tool.id == "sign":
        opts["placements"] = [{"page": 0, "kind": "text", "text": "OK", "color": (0, 0, 0), "rect": [72, 72, 120, 90]}]
    if tool.id == "unlock":
        files = [run_worker(TOOLS_BY_ID["protect"], files, {"password": "pw"})["outputs"][0]]
    target = str(inputs["dir"] / f"out{os.path.splitext(tool.default_output)[1]}") if tool.combine else None

    r = run_worker(tool, files, opts, target)
    assert not r["failures"], r["failures"]
    assert r["outputs"] and all(os.path.exists(p) for p in r["outputs"])
    # 永不覆蓋輸入檔
    assert not set(r["outputs"]) & set(files)


def test_failure_in_one_file_does_not_stop_batch(qapp, tmp_path, pdf5):
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"not a pdf at all")
    r = run_worker(TOOLS_BY_ID["rotate"], [str(bad), pdf5])
    assert len(r["outputs"]) == 1 and len(r["failures"]) == 1
    assert "修復 PDF" in r["failures"][0][1] or "損毀" in r["failures"][0][1]


def test_locked_file_reported_in_chinese(qapp, tmp_path, pdf5):
    enc = run_worker(TOOLS_BY_ID["protect"], [pdf5], {"password": "pw"})["outputs"][0]
    r = run_worker(TOOLS_BY_ID["compress"], [enc])
    assert "解除密碼" in r["failures"][0][1]


def test_running_twice_does_not_overwrite(qapp, pdf5):
    a = run_worker(TOOLS_BY_ID["rotate"], [pdf5])["outputs"][0]
    b = run_worker(TOOLS_BY_ID["rotate"], [pdf5])["outputs"][0]
    assert a != b and os.path.exists(a) and os.path.exists(b)


def test_split_modes(qapp, pdf5):
    tool = TOOLS_BY_ID["split"]
    every = run_worker(tool, [pdf5], {"mode": "every", "ranges": "", "chunk": 2})["outputs"]
    chunks = run_worker(tool, [pdf5], {"mode": "chunks", "ranges": "", "chunk": 2})["outputs"]
    ranges = run_worker(tool, [pdf5], {"mode": "ranges", "ranges": "1-2, 5", "chunk": 2})["outputs"]
    assert len(every) == 5
    assert [len(pymupdf.open(p)) for p in chunks] == [2, 2, 1]
    assert [len(pymupdf.open(p)) for p in ranges] == [2, 1]


def test_cancel_stops_before_next_file(qapp, pdf5):
    w = ToolWorker(TOOLS_BY_ID["rotate"], [pdf5] * 5, {"angle": 90})
    result = {}
    w.done.connect(result.update)
    w.progress.connect(lambda info: w.cancel())   # 第一個進度回報就取消
    w.run()
    assert result["cancelled"] and len(result["outputs"]) < 5
