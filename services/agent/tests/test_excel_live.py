"""Excel tasks (D088). The rules run everywhere; the workbook tests need Excel and start their own copy of it:
set RAVEN_TEST_EXCEL=1. They never touch a workbook the user has open."""

import ctypes
import os

import pytest

from raven_agent import excel_live as xl
from raven_agent.agent import _uses_words, activity_label
from raven_agent.desktop import TOOLS, _chord
from raven_agent.providers.base import ToolCall
from raven_agent.steps import describe


def test_remove_a_prefix_keeps_numbers_as_numbers():
    assert xl.swap(919876543210.0, "91", "", "start", None) == 9876543210.0
    assert xl.swap("+91 98765 43210", "+91", "", "start", None) == "98765 43210"
    assert xl.swap(9198.0, "98", "", "start", None) is None
    assert xl.swap(910123.0, "91", "", "start", None) == "0123"  # a leading zero survives as text
    assert xl.swap(919191.0, "91", "", "start", None) == 9191.0  # once, not every 91
    assert xl.swap(9123456789.0, "91", "", "start", 12) is None  # already a 10-digit number
    assert xl.swap("Paid", "paid", "Done", "whole", None) == "Done"
    assert xl.swap(True, "T", "", "start", None) is None and xl.swap(None, "9", "", "start", None) is None


def test_uneven_results_are_pointed_out():
    assert xl.uneven([("B2", 9876543210.0), ("B3", 9876543211.0), ("B4", 23456789.0)]) == ["B4: 23456789"]
    assert xl.uneven([("B2", "a"), ("B3", "bb")]) == []


def test_written_text():
    assert xl.typed("12.5") == 12.5 and xl.typed("00123") == "'00123" and xl.typed("") is None
    assert xl.typed("+91 98765") == "'+91 98765" and xl.typed("=A1*2") == "=A1*2" and xl.typed("-5") == -5.0
    assert xl.typed("12345678901234567") == "'12345678901234567"


@pytest.mark.parametrize("formula", ['=WEBSERVICE("https://x.test/"&A1)', "=cmd|'/c calc'!A1", "=[Other.xlsx]Sheet1!A1",
                                     '=HYPERLINK("https://x.test")', '=IMAGE("a")'])
def test_formulas_that_reach_outside_are_refused(formula):
    assert xl.OUTSIDE.search(formula)


def test_ordinary_formulas_are_allowed():
    assert not any(xl.OUTSIDE.search(f) for f in ("=SUM(B2:B9)", "=IF(A1>2,\"x\",\"y\")", "=VLOOKUP(A2,Sheet2!A:B,2,FALSE)", "=Table1[Total]"))


def test_key_names_models_write():
    assert _chord("{BACKSPACE}") == "BACKSPACE" and _chord("Control + H") == "CTRL+H" and _chord("{Del}") == "DELETE"
    assert _chord("Ctrl+Shift+S") == "Ctrl+Shift+S"


def test_wired_in():
    assert "desktop_excel" in {t.name for t in TOOLS} and activity_label("desktop_excel") == "Working in Excel"
    assert _uses_words(ToolCall("desktop_excel", {"action": "replace"})) and not _uses_words(ToolCall("desktop_excel", {"action": "read"}))
    row = describe([{"kind": "after_action", "tool": "desktop_excel", "created_at": "1", "outcome": {"status": "succeeded"},
                     "args": {"action": "replace", "find": "91", "replace_with": "", "range": "B:B"}}], [])[0]
    assert row["text"] == "Removed “91” in B:B"


@pytest.fixture(scope="module")
def excel():
    if not os.environ.get("RAVEN_TEST_EXCEL"):
        pytest.skip("set RAVEN_TEST_EXCEL=1 to test in a real Excel of its own")
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    app = comtypes.client.CreateObject("Excel.Application", dynamic=True)  # always a new process
    app.Visible, app.DisplayAlerts = True, False
    app.WindowState = -4140  # minimized: out of the user's way
    yield app
    app.Quit()


@pytest.fixture
def sheet(excel):
    book = excel.Workbooks.Add()
    ws = book.Worksheets(1)
    for r, row in enumerate([("Name", "Number", "Qty", "Price"), ("Ravi", 919876543210, 3, 10), ("Asha", "'919812345678", 1, 20),
                             ("Meera", 919000000001, 2, 5), ("Kabir", 9123456789, 4, 2.5)], 1):
        ws.Range(ws.Cells(r, 1), ws.Cells(r, 4)).Value2 = row
    hwnd = excel.ActiveWindow.Hwnd

    def do(action, **a):
        return xl.run(hwnd, {"action": action, **a}, task=do.task)

    do.task = "one"
    do.ws, do.book, do.column = ws, book, lambda c: [ws.Range(f"{c}{i}").Value2 for i in range(2, 6)]
    yield do
    book.Close(False)


def test_real_remove_91_and_undo(sheet):
    out = sheet("read")
    assert out["data"] == "A1:D5" and out["rows"][1] == [2, "Ravi", 919876543210, 3, 10] and out["rows"][2][2] == "919812345678"
    out = sheet("replace", range="B:B", find="91", replace_with="", match="start")
    assert out["changed_cells"] == 4 and out["check"] == ["B5: 23456789"]
    assert sheet.column("B") == [9876543210.0, "9812345678", 9000000001.0, 23456789.0]
    assert sheet("undo")["restored_cells"] == 4
    assert sheet.column("B") == [919876543210.0, "919812345678", 919000000001.0, 9123456789.0]
    assert sheet("replace", range="B:B", find="91", match="start", length=12)["changed_cells"] == 3
    with pytest.raises(xl.ExcelError, match="No cell in"):
        sheet("replace", range="B:B", find="77", match="start")


def test_real_formulas_and_values(sheet):
    sheet("write", range="E1", values=[["Total"]])
    assert sheet("write", range="E2:E5", values=[["=C2*D2"]])["now"] == [[30], [20], [10], [10]]
    assert sheet.ws.Range("E4").Formula == "=C4*D4"
    out = sheet("write", range="D6", values=[["Sum", "=SUM(E2:E5)"], ["Code", "00123"], ["Date", "2026-12-05"], ["Bad", "=1/0"]])
    assert out["now"][0] == ["Sum", 70] and out["now"][1] == ["Code", "00123"] and out["check"] == ["E9: #DIV/0!"]
    assert sheet.ws.Range("E8").Value2 == 46361 and "shown as" in str(sheet("read", range="E8")["rows"])
    assert "E2: =C2*D2" in sheet("read")["formulas"]
    sheet("undo")
    assert sheet.ws.Range("E6").Value2 is None and sheet.ws.Range("E2").Value2 == 30
    assert sheet("replace", range="A1:E5", find="Total", replace_with="Amount")["changed_cells"] == 1


def test_real_sort_keeps_rows_together(sheet):
    out = sheet("sort", range="A1:A5", column="A")
    assert out["sorted"] == "A1:D5" and sheet.column("A") == ["Asha", "Kabir", "Meera", "Ravi"]
    assert sheet.column("C") == [1.0, 4.0, 2.0, 3.0]
    sheet("undo")
    assert sheet.column("A") == ["Ravi", "Asha", "Meera", "Kabir"] and sheet.column("C") == [3.0, 1.0, 2.0, 4.0]


def test_real_undo_refuses_after_the_user_edits(sheet):
    sheet("write", range="C2", values=[["9"]], overwrite=True)
    sheet.ws.Range("C2").Value2 = 7
    with pytest.raises(xl.ExcelError, match="changed since"):
        sheet("undo")
    assert sheet.ws.Range("C2").Value2 == 7


def test_real_format_filter_insert_sheets_chart(sheet):
    sheet("format", range="A1:D1", bold=True, fill="1F6B43", color="FFFFFF", width="auto", align="center", border=True)
    top = sheet.ws.Range("A1")
    assert top.Font.Bold and top.Interior.Color == 0x436B1F and top.HorizontalAlignment == -4108
    assert sheet("filter", range="A1:D5", column="C", criteria=">2")["rows_shown"] == 2
    assert "filtered" in sheet("read") and sheet("filter", range="A1:D5")["filter"] == "cleared"
    assert sheet("chart", range="C1:D5", chart_type="column", title="Orders")["series"] == 2
    assert sheet("insert", range="3:3")["data"] == "A1:D6"
    assert "Summary" in sheet("add_sheet", name="Summary")["sheets"]
    assert sheet("read", sheet="sheet1")["sheet"] == "Sheet1"
    assert sheet("rename_sheet", sheet="Summary", name="Totals")["sheets"].count("Totals") == 1
    for call in ({"action": "read", "sheet": "Nope"}, {"action": "save"}, {"action": "write", "range": "A9", "values": [["=WEBSERVICE(A1)"]]}):
        with pytest.raises(xl.ExcelError):
            sheet(**call)


def test_real_protected_sheet_says_so(sheet):
    sheet.ws.Protect()
    with pytest.raises(xl.ExcelError):
        sheet("write", range="A2", values=[["x"]])
    sheet.ws.Unprotect()


def test_real_thousand_rows_in_reasonable_time(sheet):
    import time

    sheet.ws.Range("H1:H1500").Value2 = xl._block([919800000000.0 + i for i in range(1, 1501)])
    start = time.monotonic()
    assert sheet("replace", range="H:H", find="91", match="start")["changed_cells"] == 1500
    assert time.monotonic() - start < 20 and sheet.ws.Range("H1500").Value2 == 9800001500


def test_real_a_short_range_is_reported_as_not_done(sheet):
    out = sheet("replace", range="B2:B3", find="91", match="start")
    assert out["changed_cells"] == 2 and out["not_done"].startswith("2 more cells") and "B4: 919000000001" in out["not_done"]
    assert "not_done" not in sheet("replace", range="B:B", find="91", match="start")


def test_real_filled_cells_are_not_overwritten_by_accident(sheet):
    with pytest.raises(xl.ExcelError, match="first empty column is E"):
        sheet("write", range="D1:D5", values=[["Total"], ["=1"], ["=2"], ["=3"], ["=4"]])
    assert sheet.column("D") == [10.0, 20.0, 5.0, 2.5]
    assert sheet("write", range="C2", values=[["5"]], overwrite=True)["replaced_filled_cells"] == 1


def test_real_repeating_a_replace_does_not_cut_a_number_twice(sheet):
    sheet.ws.Range("B5").Value2 = 919123456789
    sheet("replace", range="B4:B5", find="91", match="start")
    out = sheet("replace", range="B:B", find="91", match="start")
    assert out["changed_cells"] == 2 and "1 cells already done" in out["left_alone"]
    assert sheet.column("B") == [9876543210.0, "9812345678", 9000000001.0, 9123456789.0]
    assert sheet("replace", range="B:B", find="91", match="start")["changed_cells"] == 0
    sheet.task = "two"  # a new request may mean it
    assert sheet("replace", range="B:B", find="91", match="start")["changed_cells"] == 1
