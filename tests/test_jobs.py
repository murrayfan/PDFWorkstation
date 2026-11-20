from pdf_master.errors import friendly_error
from pdf_master.jobs import Job, unique_path


def test_unique_path_never_overwrites(tmp_path):
    p = tmp_path / "a.pdf"
    assert unique_path(str(p)) == str(p)
    p.write_bytes(b"x")
    assert unique_path(str(p)) == str(tmp_path / "a (1).pdf")
    (tmp_path / "a (1).pdf").write_bytes(b"x")
    assert unique_path(str(p)) == str(tmp_path / "a (2).pdf")


def test_job_output_file_beside_source(tmp_path):
    src = tmp_path / "report.pdf"
    src.write_bytes(b"x")
    job = Job({})
    out = job.output_file(str(src), "_rotated", ".pdf")
    assert out == str(tmp_path / "report_rotated.pdf")
    # 同名 (例如 PDF 轉 Word 輸出 .pdf → .pdf 的情況) 也不會覆蓋原檔
    assert job.output_file(str(src), "", ".pdf") == str(tmp_path / "report (1).pdf")


def test_job_output_folder(tmp_path):
    src = tmp_path / "a.pdf"
    d1 = Job({}).output_folder(str(src), "_split")
    d2 = Job({}).output_folder(str(src), "_split")
    assert d1 != d2 and d2.endswith("a_split (1)")


def test_friendly_errors():
    assert "其他程式" in friendly_error(PermissionError(13, "denied"), r"C:\x.pdf")
    assert "找不到" in friendly_error(FileNotFoundError(), r"C:\x.pdf")
    assert friendly_error(ValueError("頁碼無效"), "x") == "頁碼無效"

    class FileDataError(Exception):
        pass

    assert "修復 PDF" in friendly_error(FileDataError("bad"), "x.pdf")
