import os
import random
import re

import openpyxl
import pytest
from openpyxl.styles import Color, Font, PatternFill

from pdf_master.excel_converter import ExcelConverter, sanitize_filename


def test_builtin_engine_one_pdf_per_sheet(tmp_path, sample_xlsx):
    files = ExcelConverter.convert_file(sample_xlsx, str(tmp_path / "out"), engine="builtin")
    names = [os.path.basename(f) for f in files]
    assert names == [
        "sample_2026年度銷售報表.pdf",
        "sample_工程部門名單.pdf",
        "sample_財務統計(Q1-Q4).pdf",
    ]
    assert all(os.path.getsize(f) > 0 for f in files)


def test_unique_path_does_not_overwrite(tmp_path, sample_xlsx):
    out = str(tmp_path / "out")
    first = ExcelConverter.convert_file(sample_xlsx, out, engine="builtin")
    second = ExcelConverter.convert_file(sample_xlsx, out, engine="builtin")
    assert not set(first) & set(second)


def test_sanitize_filename():
    assert sanitize_filename('a/b:c*d?"e<f>g|h') == "a_b_c_d__e_f_g_h"


@pytest.mark.parametrize("n", [1, 2, 7, 20, 21, 30, 60, 100])
def test_column_percentages_positive_and_sum_100(n):
    pcts = ExcelConverter._column_percentages([random.randint(2, 40) for _ in range(n)])
    assert len(pcts) == n and sum(pcts) == 100 and min(pcts) >= 1


def test_column_percentages_over_100_columns_left_to_layout():
    assert set(ExcelConverter._column_percentages([5] * 120)) == {0}


def test_wide_sheet_html_widths(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    for c in range(1, 31):
        ws.cell(1, c, f"欄{c}")
        ws.cell(2, c, f"R2C{c}")
    html = ExcelConverter._sheet_to_html(ws, 30, True)
    pcts = [int(x) for x in re.findall(r"<th width='(-?\d+)%'", html)]
    assert len(pcts) == 30 and sum(pcts) == 100 and min(pcts) > 0


def test_theme_colors_do_not_break_html():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "h"
    ws["A2"] = "v"
    ws["A2"].fill = PatternFill("solid", fgColor=Color(theme=4))
    ws["A2"].font = Font(color=Color(theme=1))
    html = ExcelConverter._sheet_to_html(ws, 1, True)
    assert "str'>" not in html
    assert "<td width='100%'>v</td>" in html


def test_rgb_colors_are_kept():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "h"
    ws["A2"] = "v"
    ws["A2"].fill = PatternFill("solid", fgColor="FFFFEB3B")
    html = ExcelConverter._sheet_to_html(ws, 1, True)
    assert "background-color: #FFEB3B;" in html
