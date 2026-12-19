"""Render Raven's typed tables as editable, native Excel workbooks."""

from __future__ import annotations

import hashlib
import math
import os
import re
from datetime import date
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from xlsxwriter import Workbook

from .model import Column, DocError, Document, Table, totals

HEADER_ROW = 3
NUMERIC_TYPES = {"number", "currency", "duration", "year"}


def _unique_label(label: str, used: set[str], limit: int) -> str:
    root = label[:limit]
    name = root
    index = 2
    while name.casefold() in used:
        suffix = f" ({index})"
        name = root[:limit - len(suffix)] + suffix
        index += 1
    used.add(name.casefold())
    return name


def _format_code(col: Column) -> str | None:
    if col.type == "date":
        return "yyyy-mm-dd"
    if col.type == "year":
        return "0"
    if col.type == "currency":
        return f'"{col.currency} " #,##0.00'
    if col.type in ("number", "duration"):
        return "#,##0.00"
    return None


def _write_table(book: Workbook, sheet_name: str, table: Table, document: Document, version: int) -> None:
    sheet = book.add_worksheet(sheet_name)
    sheet.hide_gridlines(2)
    sheet.freeze_panes(HEADER_ROW + 1, 0)
    sheet.write_string(0, 0, table.title or document.title, book.add_format({"bold": True, "font_size": 17}))
    sheet.set_row(0, 26)
    sheet.write_string(1, 0, document.summary or f"{document.title} · version {version}")
    sheet.set_row(HEADER_ROW, 24)

    headers: set[str] = set()
    col_options = []
    col_formats = []
    header_format = book.add_format({"text_wrap": True})
    sums = totals(table)
    for index, col in enumerate(table.columns):
        label = col.name.strip() or col.key
        if col.unit and col.type in ("number", "duration"):
            label += f" ({col.unit})"
        header = _unique_label(label, headers, 255)
        code = _format_code(col)
        fmt = book.add_format({"num_format": code}) if code else None
        col_formats.append(fmt)
        options = {"header": header, "header_format": header_format}
        if fmt:
            options["format"] = fmt
        if col.key in sums:
            options.update(total_function="sum", total_value=sums[col.key]["sum"])
        elif index == 0 and sums:
            options["total_string"] = "Visible total"
        col_options.append(options)
        values = (str(row.cells[col.key].value) for row in table.rows if col.key in row.cells)
        width = max(len(header), max((len(value.split("\n")[0]) for value in values), default=0))
        sheet.set_column(index, index, min(48, max(14, width + 4)), fmt)

    last_data_row = HEADER_ROW + max(1, len(table.rows))
    last_column = len(table.columns) - 1
    last_table_row = last_data_row + bool(sums)
    if sheet.add_table(HEADER_ROW, 0, last_table_row, last_column, {
        "name": f"RavenTable{table.id[1:]}",
        "columns": col_options, "total_row": bool(sums), "style": "Table Style Medium 2",
    }) != 0:
        raise DocError("workbook_render", f"Excel could not create the table on {sheet_name}.")

    unknown_format = book.add_format({"italic": True, "font_color": "#687384"})
    for row_index, row in enumerate(table.rows, start=HEADER_ROW + 1):
        for col_index, (col, fmt) in enumerate(zip(table.columns, col_formats)):
            cell = row.cells.get(col.key)
            if cell is None or cell.status == "unknown":
                sheet.write_string(row_index, col_index, "Unknown", unknown_format)
            elif col.type in NUMERIC_TYPES:
                try:
                    value = float(cell.value)
                except (OverflowError, TypeError, ValueError):
                    raise DocError("bad_value", f"{col.name} exceeds the Excel numeric range.") from None
                if not math.isfinite(value):
                    raise DocError("bad_value", f"{col.name} must be a finite number.")
                sheet.write_number(row_index, col_index, value, fmt)
            elif col.type == "date" and (day := date.fromisoformat(str(cell.value))).year >= 1900:
                sheet.write_datetime(row_index, col_index, day, fmt)
            elif sheet.write_string(row_index, col_index, str(cell.value)) != 0:
                raise DocError("workbook_render", f"{col.name} contains text too long for an Excel cell.")
            if cell:
                note = "\n".join(part for part in (
                    "Inferred value" if cell.status == "inferred" else "",
                    f"Source: {cell.source}" if cell.source else "",
                    cell.note or "",
                ) if part)
                if note:
                    sheet.write_comment(row_index, col_index, note)

    if table.chart and table.rows:
        category = next(i for i, col in enumerate(table.columns) if col.key == table.chart.category)
        metric = next(i for i, col in enumerate(table.columns) if col.key == table.chart.value)
        chart = book.add_chart({"type": table.chart.type})
        chart.add_series({
            "name": [sheet_name, HEADER_ROW, metric],
            "categories": [sheet_name, HEADER_ROW + 1, category, last_data_row, category],
            "values": [sheet_name, HEADER_ROW + 1, metric, last_data_row, metric],
        })
        chart_title = f"{table.columns[metric].name} by {table.columns[category].name}".strip()
        chart.set_title({"name": chart_title.lstrip("=").lstrip()})
        chart.set_legend({"none": True})
        sheet.insert_chart(HEADER_ROW, last_column + 2, chart)
    if document.notes:
        sheet.write_string(last_table_row + 2, 0, document.notes)


def write_xlsx(document: Document, path: Path, *, version: int) -> str:
    """Publish only a complete workbook with the expected worksheet and table parts."""
    if not document.tables:
        raise DocError("bad_arguments", "An Excel workbook needs at least one table.")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".xlsx.tmp")
    try:
        with Workbook(tmp, {"strings_to_formulas": False, "strings_to_urls": False}) as book:
            book.set_properties({"title": document.title, "author": "Raven"})
            seen = {"history"}
            for index, table in enumerate(document.tables, 1):
                candidate = re.sub(r"[:\\/?*'\[\]\x00-\x1f]", " ", table.title or "").strip()
                name = _unique_label(candidate or f"Table {index}", seen, 31)
                _write_table(book, name, table, document, version)
        with ZipFile(tmp) as saved:
            expected = {f"xl/{folder}/{stem}{index}.xml"
                        for index in range(1, len(document.tables) + 1)
                        for folder, stem in (("worksheets", "sheet"), ("tables", "table"))}
            if saved.testzip() or not expected.issubset(saved.namelist()):
                raise DocError("workbook_render", "The Excel file did not pass verification.")
            for entry in expected:
                ElementTree.fromstring(saved.read(entry))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return hashlib.sha256(path.read_bytes()).hexdigest()
