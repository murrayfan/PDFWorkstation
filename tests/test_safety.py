"""安全性與原檔保護：安全取代、失敗時清除不完整輸出、合併類先寫暫存、塗黑清除殘留、整理頁面取代失敗。"""
import os

import pymupdf
import pytest

from pdf_master import jobs
from pdf_master.jobs import Job, replace_file, same_file
from pdf_master.pdf_tools import PDFMasterTools as T
from pdf_master.registry import Tool
from pdf_master.worker import ToolWorker


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def run(tool, files, target=None):
    w = ToolWorker(tool, files, {}, target=target)
    result = {}
    w.done.connect(result.update)
    w.run()
    return result


# ---------------------------------------------------------------- 安全取代
def test_replace_file_same_volume(tmp_path):
    src, dst = tmp_path / "new.pdf", tmp_path / "old.pdf"
    src.write_bytes(b"NEW")
    dst.write_bytes(b"OLD")
    replace_file(str(src), str(dst))
    assert dst.read_bytes() == b"NEW" and not src.exists()


def test_replace_file_cross_volume_keeps_original_on_failure(tmp_path, monkeypatch):
    src, dst = tmp_path / "new.pdf", tmp_path / "old.pdf"
    src.write_bytes(b"NEW")
    dst.write_bytes(b"OLD")
    real_replace = os.replace
    calls = []

    def fake_replace(a, b):
        calls.append((a, b))
        if len(calls) == 1:                      # 第一次：模擬跨磁碟
            raise OSError(18, "not same device", None, jobs.ERROR_NOT_SAME_DEVICE)
        return real_replace(a, b)
    monkeypatch.setattr(jobs.os, "replace", fake_replace)

    # 複製中途失敗 (例如磁碟滿)：原本的目的檔與來源檔都完好，不留暫存檔
    def broken_copy(a, b):
        open(b, "wb").write(b"PARTIAL")
        raise OSError("disk full")
    monkeypatch.setattr(jobs.shutil, "copy2", broken_copy)
    with pytest.raises(OSError, match="disk full"):
        replace_file(str(src), str(dst))
    assert dst.read_bytes() == b"OLD" and src.read_bytes() == b"NEW"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["new.pdf", "old.pdf"]

    # 正常跨磁碟：完整取代
    calls.clear()
    monkeypatch.undo()
    monkeypatch.setattr(jobs.os, "replace", fake_replace)
    replace_file(str(src), str(dst))
    assert dst.read_bytes() == b"NEW" and not src.exists()


def test_same_file():
    assert same_file("C:/A/b.pdf", "c:\\a\\B.PDF")
    assert not same_file("C:/a/b.pdf", "C:/a/c.pdf")


# ---------------------------------------------------------------- 失敗 / 取消時清除不完整輸出
def test_failed_job_removes_partial_output_but_not_source(qapp, tmp_path):
    src = tmp_path / "doc.pdf"
    src.write_bytes(b"%PDF original")

    def boom(job, s):
        with open(job.output_file(s, "_x", ".pdf"), "wb") as f:
            f.write(b"half written")
        os.makedirs(os.path.join(job.output_folder(s, "_pages"), "sub"))
        raise RuntimeError("crash in the middle")
    tool = Tool("t", "T", "", "edit", "", [".pdf"], "Go", boom)
    r = run(tool, [str(src)])
    assert len(r["failures"]) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["doc.pdf"]
    assert src.read_bytes() == b"%PDF original"


def test_job_cleanup_only_touches_its_own_paths(tmp_path):
    keep = tmp_path / "a_x.pdf"
    keep.write_bytes(b"existing")             # 已存在 → output_file 會配發 a_x (1).pdf
    job = Job({})
    p = job.output_file(str(tmp_path / "a.pdf"), "_x", ".pdf")
    open(p, "wb").write(b"new")
    job.cleanup()
    assert keep.read_bytes() == b"existing" and not os.path.exists(p)


# ---------------------------------------------------------------- 合併類：先寫暫存，成功才取代
def test_combine_failure_leaves_existing_target_untouched(qapp, tmp_path):
    target = tmp_path / "result.pdf"
    target.write_bytes(b"previous result")

    def half_then_crash(job, files):
        open(job.target, "wb").write(b"partial")
        raise RuntimeError("crash")
    tool = Tool("c", "C", "", "organize", "", [".pdf"], "Go", half_then_crash, combine=True)
    r = run(tool, ["a.pdf"], target=str(target))
    assert r["failures"] and target.read_bytes() == b"previous result"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["result.pdf"]

    def ok(job, files):
        open(job.target, "wb").write(b"merged")
        return job.target
    tool = Tool("c", "C", "", "organize", "", [".pdf"], "Go", ok, combine=True)
    r = run(tool, ["a.pdf"], target=str(target))
    assert r["outputs"] == [str(target)] and target.read_bytes() == b"merged"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["result.pdf"]


# ---------------------------------------------------------------- 整理頁面：取代失敗時原檔不變、不留暫存
def test_organize_replace_failure_keeps_original(tmp_path, pdf5, monkeypatch):
    original = open(pdf5, "rb").read()
    from pdf_master import pdf_tools

    def locked(a, b):
        raise PermissionError("file is open in another program")
    monkeypatch.setattr(pdf_tools.os, "replace", locked)
    with pytest.raises(PermissionError):
        T.organize_pdf([{"src": pdf5, "page": 0, "rotate": 0}], pdf5)
    assert open(pdf5, "rb").read() == original
    assert not os.path.exists(pdf5 + ".tmp")


# ---------------------------------------------------------------- 塗黑：清除殘留在其他地方的關鍵字
def test_redact_scrubs_bookmarks_annotations_metadata(tmp_path):
    secret = "A123456789"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), f"ID: {secret}")
    page.insert_text((72, 120), "public text")
    page.add_text_annot((300, 300), f"note about {secret}")
    page.add_text_annot((300, 400), "harmless note")
    doc.set_toc([[1, f"Chapter {secret}", 1], [1, "Intro", 1]])
    doc.set_metadata({"author": secret, "title": "t"})
    doc.set_xml_metadata(f"<x:xmpmeta xmlns:x='adobe:ns:meta/'><s>{secret}</s></x:xmpmeta>")
    src = tmp_path / "s.pdf"
    doc.save(src)

    logs = []
    out = T.redact_pdf(str(src), str(tmp_path / "r.pdf"), secret, progress_cb=logs.append)
    r = pymupdf.open(out)
    assert secret not in r[0].get_text() and "public text" in r[0].get_text()
    assert [a.info["content"] for a in r[0].annots()] == ["harmless note"]
    assert [t[1] for t in r.get_toc()] == ["Chapter " + "█" * len(secret), "Intro"]
    assert secret not in str(r.metadata) and secret not in r.get_xml_metadata()
    raw = open(out, "rb").read()
    assert secret.encode() not in raw
    assert any("書籤 / 註解" in i.get("message", "") for i in logs)
