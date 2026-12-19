"""Canonical document model and bounded table operations.

A Raven document is structured data first; DOCX and the chat preview are renderings of it.

    Document  title, summary, tables[], notes
    Table     id, title, columns[], rows[], totals[]
    Column    key, name, type (text | number | currency | duration | date | url), currency (ISO 4217) or unit
    Row       row_id (stable: r1, r2, ... never reused), cells {column key -> Cell}
    Cell      value, status (known | unknown | inferred), source (http(s) URL or "user"), note

Rules (plan section on tables):
* Unknown is explicit: status "unknown", value null. It is never rendered as blank or zero.
* A blank text value ("") is known and empty; 0 is a known number. All three stay distinct.
* Values are typed and validated per column; a currency column carries one currency code; a duration
  column carries a unit; dates are ISO YYYY-MM-DD.
* Row selection by matching values must be unique; several matches is an ``Ambiguous`` error listing the
  candidates, so the assistant asks the user instead of guessing.
* Every operation returns a NEW document object; the store saves it as a new version.
"""

from __future__ import annotations

import copy
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ColumnType = Literal["text", "number", "currency", "duration", "date", "url", "year"]
Status = Literal["known", "unknown", "inferred"]
DURATION_UNITS = ("minutes", "hours", "days", "weeks", "months", "years")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_ROWS = 500
MAX_COLUMNS = 20


class DocError(Exception):
    """A document operation was refused; the message is safe to show the model and the user."""

    def __init__(self, code: str, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


class Ambiguous(DocError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Column(Strict):
    key: str
    name: str = Field(min_length=1, max_length=80)
    type: ColumnType = "text"
    currency: str | None = None  # ISO 4217, currency columns only
    unit: str | None = None  # duration columns (DURATION_UNITS) or free unit for number columns

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not KEY_RE.match(v):
            raise ValueError("column key must be lower_snake_case, starting with a letter")
        return v

    @model_validator(mode="after")
    def _type_extras(self) -> "Column":
        if self.type == "currency":
            if not self.currency or not re.fullmatch(r"[A-Z]{3}", self.currency):
                raise ValueError(f"currency column {self.key!r} needs a 3-letter ISO currency code (e.g. INR, USD)")
        elif self.currency is not None:
            raise ValueError(f"only currency columns take a currency code ({self.key!r})")
        if self.type == "duration" and self.unit not in DURATION_UNITS:
            raise ValueError(f"duration column {self.key!r} needs a unit: one of {', '.join(DURATION_UNITS)}")
        return self


class Cell(Strict):
    value: str | float | int | None = None
    status: Status = "known"
    source: str | None = None  # http(s) URL, or "user" for a value the user stated
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _consistent(self) -> "Cell":
        if self.status == "unknown":
            if self.value not in (None, ""):
                raise ValueError("an unknown cell has no value (use status 'inferred' for an estimate)")
            self.value = None
        elif self.value is None:
            raise ValueError("a known or inferred cell needs a value (use status 'unknown' if it was not found)")
        if self.source is not None and self.source != "user" and not re.match(r"^https?://", self.source):
            raise ValueError("source must be an http(s) URL or 'user'")
        return self


class Row(Strict):
    row_id: str
    cells: dict[str, Cell]


class TableChart(Strict):
    category: str
    value: str
    type: Literal["column", "line", "bar"] = "column"


class Table(Strict):
    id: str
    title: str | None = Field(default=None, max_length=200)
    columns: list[Column]
    rows: list[Row] = Field(default_factory=list)
    totals: list[str] = Field(default_factory=list)  # column keys summed in a totals row
    chart: TableChart | None = None
    next_row: int = 1

    @model_validator(mode="after")
    def _shape(self) -> "Table":
        keys = [c.key for c in self.columns]
        if not 1 <= len(keys) <= MAX_COLUMNS:
            raise ValueError(f"a table needs 1-{MAX_COLUMNS} columns")
        if len(set(keys)) != len(keys):
            raise ValueError("column keys must be unique")
        if len(self.rows) > MAX_ROWS:
            raise ValueError(f"at most {MAX_ROWS} rows")
        for k in self.totals:
            col = next((c for c in self.columns if c.key == k), None)
            if col is None or col.type not in ("number", "currency", "duration"):
                raise ValueError(f"totals only apply to number, currency or duration columns ({k!r})")
        if self.chart:
            if self.chart.category not in keys or self.chart.category == self.chart.value:
                raise ValueError("chart category must name a different column in this table")
            metric = next((col for col in self.columns if col.key == self.chart.value), None)
            if metric is None or metric.type not in ("number", "currency", "duration", "year"):
                raise ValueError("chart value must name a numeric column in this table")
        return self


class Document(Strict):
    title: str = Field(min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)
    tables: list[Table] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=4000)


# ---- typed values -------------------------------------------------------------------------------------

def coerce(col: Column, cell: Cell) -> Cell:
    """Validate and normalise a cell for its column. Raises DocError on a type mismatch."""
    if cell.status == "unknown":
        return cell
    v = cell.value
    if col.type == "text":
        return cell.model_copy(update={"value": str(v)})
    if col.type in ("number", "currency", "duration"):
        if isinstance(v, bool):
            raise DocError("bad_value", f"{col.name}: expected a number, got {v!r}")
        if isinstance(v, str):
            raw = v.strip().replace(",", "").replace("_", "")
            if col.type == "currency":
                raw = re.sub(rf"^(?:{col.currency}|[$€£₹¥])\s*", "", raw, flags=re.I)
            try:
                d = Decimal(raw)
            except InvalidOperation:
                raise DocError("bad_value", f"{col.name}: expected a number, got {v!r}") from None
            v = int(d) if d == d.to_integral_value() else float(d)
        if col.type == "duration" and v < 0:
            raise DocError("bad_value", f"{col.name}: a duration cannot be negative")
        return cell.model_copy(update={"value": v})
    if col.type == "year":
        try:
            y = int(str(v).strip())
        except ValueError:
            raise DocError("bad_value", f"{col.name}: expected a year such as 1610, got {v!r}") from None
        if not -9999 <= y <= 9999:
            raise DocError("bad_value", f"{col.name}: {v!r} is not a plausible year")
        return cell.model_copy(update={"value": y})
    if col.type == "date":
        try:
            return cell.model_copy(update={"value": date.fromisoformat(str(v)).isoformat()})
        except ValueError:
            raise DocError("bad_value", f"{col.name}: dates must be YYYY-MM-DD, got {v!r}") from None
    if col.type == "url":
        if not re.match(r"^https?://\S+$", str(v)):
            raise DocError("bad_value", f"{col.name}: expected an http(s) URL, got {v!r}")
        return cell.model_copy(update={"value": str(v)})
    raise DocError("bad_value", f"unsupported column type {col.type}")


def fmt_number(v: float | int) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) else f"{v:,.2f}".rstrip("0").rstrip(".")


def display(col: Column, cell: Cell | None) -> str:
    """Text shown in previews and DOCX cells (without source markers)."""
    if cell is None or cell.status == "unknown":
        return "Unknown"
    v = cell.value
    if col.type == "currency":
        text = f"{col.currency} {fmt_number(v)}"  # type: ignore[arg-type]
    elif col.type == "duration":
        text = f"{fmt_number(v)} {col.unit}"  # type: ignore[arg-type]
    elif col.type == "year":
        text = str(v)  # never "1,610"
    elif col.type == "number":
        text = fmt_number(v) + (f" {col.unit}" if col.unit else "")  # type: ignore[arg-type]
    else:
        text = str(v)
    return f"{text} (inferred)" if cell.status == "inferred" else text


def totals(table: Table) -> dict[str, dict[str, Any]]:
    """Sum of each totals column over known/inferred values, with the count of unknowns excluded."""
    out: dict[str, dict[str, Any]] = {}
    for key in table.totals:
        vals = [r.cells.get(key) for r in table.rows]
        known = [c.value for c in vals if c is not None and c.status != "unknown"]
        out[key] = {"sum": sum(known) if known else 0, "unknown": sum(1 for c in vals if c is None or c.status == "unknown")}
    return out


# ---- operations (each returns a new Document) ---------------------------------------------------------

def new_document(title: str, tables: list[dict[str, Any]], summary: str | None = None, notes: str | None = None) -> Document:
    doc = Document(title=title, summary=summary, notes=notes)
    for i, t in enumerate(tables, start=1):
        cols = [Column.model_validate(c) for c in t.get("columns", [])]
        table = Table(id=f"t{i}", title=t.get("title"), columns=cols, totals=t.get("totals", []), chart=t.get("chart"))
        doc.tables.append(table)
        for row in t.get("rows", []):
            _append_row(table, row)
    return Document.model_validate(doc.model_dump())


def _table(doc: Document, table_id: str | None) -> Table:
    if table_id is None:
        if len(doc.tables) == 1:
            return doc.tables[0]
        raise DocError("table_required", "This document has several tables; say which one (table_id).",
                       tables=[t.id for t in doc.tables])
    t = next((t for t in doc.tables if t.id == table_id), None)
    if t is None:
        raise DocError("no_such_table", f"No table {table_id!r}.", tables=[t.id for t in doc.tables])
    return t


def _column(table: Table, key: str) -> Column:
    col = next((c for c in table.columns if c.key == key), None)
    if col is None:
        raise DocError("no_such_column", f"No column {key!r}.", columns=[c.key for c in table.columns])
    return col


def _cells(table: Table, raw: dict[str, Any]) -> dict[str, Cell]:
    cells: dict[str, Cell] = {}
    for key, val in raw.items():
        col = _column(table, key)
        cell = Cell.model_validate(val if isinstance(val, dict) else {"value": val})
        cells[key] = coerce(col, cell)
    # Columns not given are explicitly unknown, never silently blank.
    for col in table.columns:
        cells.setdefault(col.key, Cell(status="unknown"))
    return cells


def _append_row(table: Table, raw: dict[str, Any]) -> str:
    if len(table.rows) >= MAX_ROWS:
        raise DocError("too_many_rows", f"A table holds at most {MAX_ROWS} rows.")
    row_id = f"r{table.next_row}"
    table.next_row += 1
    table.rows.append(Row(row_id=row_id, cells=_cells(table, raw)))
    return row_id


def _norm(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def find_row(table: Table, row_id: str | None = None, match: dict[str, Any] | None = None) -> Row:
    if row_id:
        row = next((r for r in table.rows if r.row_id == row_id), None)
        if row is None:
            raise DocError("no_such_row", f"No row {row_id!r}.")
        return row
    if not match:
        raise DocError("row_required", "Say which row: row_id, or match on column values.")
    for key in match:
        _column(table, key)

    def hits(exact: bool) -> list[Row]:
        out = []
        for r in table.rows:
            ok = True
            for key, want in match.items():
                c = r.cells.get(key)
                have = "" if c is None or c.value is None else _norm(c.value)
                w = _norm(want)
                if not (have == w if exact else w in have):
                    ok = False
                    break
            if ok:
                out.append(r)
        return out

    found = hits(True) or hits(False)
    if not found:
        raise DocError("no_matching_row", f"No row matches {match}.")
    if len(found) > 1:
        first = table.columns[0].key
        raise Ambiguous("ambiguous_row", f"{len(found)} rows match {match}; ask the user which one.",
                        candidates=[{"row_id": r.row_id, first: r.cells[first].value if first in r.cells else None}
                                    for r in found])
    return found[0]


def apply(doc: Document, op: str, args: dict[str, Any]) -> tuple[Document, str]:
    """Apply one bounded edit. Returns (new document, one-line change summary)."""
    doc = Document.model_validate(copy.deepcopy(doc.model_dump()))
    table = _table(doc, args.get("table_id"))
    if op == "add_row":
        row_id = _append_row(table, args.get("cells") or {})
        summary = f"added row {row_id}"
    elif op == "update_cell":
        row = find_row(table, args.get("row_id"), args.get("match"))
        col = _column(table, args.get("column", ""))
        before = display(col, row.cells.get(col.key))
        cell = Cell.model_validate(args.get("cell") if isinstance(args.get("cell"), dict) else {"value": args.get("value")})
        row.cells[col.key] = coerce(col, cell)
        summary = f"{row.row_id}.{col.key}: {before} -> {display(col, row.cells[col.key])}"
    elif op == "remove_row":
        row = find_row(table, args.get("row_id"), args.get("match"))
        table.rows = [r for r in table.rows if r.row_id != row.row_id]
        summary = f"removed row {row.row_id}"
    elif op == "sort":
        col = _column(table, args.get("column", ""))
        desc = args.get("order", "asc") == "desc"
        known = [r for r in table.rows if r.cells.get(col.key) and r.cells[col.key].status != "unknown"]
        unknown = [r for r in table.rows if r not in known]
        key = (lambda r: _norm(r.cells[col.key].value)) if col.type in ("text", "url") else (lambda r: r.cells[col.key].value)
        table.rows = sorted(known, key=key, reverse=desc) + unknown  # unknowns always last
        summary = f"sorted by {col.key} {'descending' if desc else 'ascending'}"
    elif op == "add_column":
        col = Column.model_validate(args.get("column_def") or {})
        if any(c.key == col.key for c in table.columns):
            raise DocError("column_exists", f"Column {col.key!r} already exists.")
        if len(table.columns) >= MAX_COLUMNS:
            raise DocError("too_many_columns", f"At most {MAX_COLUMNS} columns.")
        table.columns.append(col)
        for r in table.rows:
            r.cells[col.key] = Cell(status="unknown")
        summary = f"added column {col.key}"
    elif op == "remove_column":
        col = _column(table, args.get("column", ""))
        if len(table.columns) == 1:
            raise DocError("last_column", "A table needs at least one column.")
        table.columns = [c for c in table.columns if c.key != col.key]
        table.totals = [k for k in table.totals if k != col.key]
        for r in table.rows:
            r.cells.pop(col.key, None)
        summary = f"removed column {col.key}"
        if table.chart and col.key in (table.chart.category, table.chart.value):
            table.chart = None
            summary += " and its chart"
    elif op == "set_totals":
        wanted = list(args.get("columns") or [])
        for key in wanted:
            if _column(table, key).type not in ("number", "currency", "duration"):
                raise DocError("bad_totals", f"Totals only apply to number, currency or duration columns ({key!r}).")
        table.totals = wanted
        summary = f"totals: {', '.join(table.totals) or 'none'}"
    else:
        raise DocError("bad_op", f"Unknown table operation {op!r}.")
    return Document.model_validate(doc.model_dump()), f"{table.id}: {summary}"


def sources(doc: Document) -> list[str]:
    """Distinct URL sources in reading order; numbered [1], [2], ... in previews and DOCX."""
    seen: list[str] = []
    for t in doc.tables:
        for r in t.rows:
            for c in t.columns:
                cell = r.cells.get(c.key)
                if cell and cell.source and cell.source != "user" and cell.source not in seen:
                    seen.append(cell.source)
    return seen


def preview(doc: Document) -> dict[str, Any]:
    """The chat preview: the same cell texts, statuses and source numbers the DOCX shows."""
    srcs = sources(doc)
    index = {u: i for i, u in enumerate(srcs, start=1)}
    out = []
    for t in doc.tables:
        tot = totals(t)
        out.append({
            "id": t.id, "title": t.title, "columns": [c.name for c in t.columns],
            "rows": [{"row_id": r.row_id, "cells": [
                {"text": display(c, r.cells.get(c.key)),
                 "status": (r.cells[c.key].status if c.key in r.cells else "unknown"),
                 "source": (index.get(r.cells[c.key].source) if c.key in r.cells and r.cells[c.key].source != "user" else None),
                 "user": bool(c.key in r.cells and r.cells[c.key].source == "user")}
                for c in t.columns]} for r in t.rows],
            "totals": [(display(c, Cell(value=tot[c.key]["sum"])) + (f" (excludes {tot[c.key]['unknown']} unknown)" if tot[c.key]["unknown"] else ""))
                       if c.key in tot else "" for c in t.columns] if t.totals else None,
        })
    return {"title": doc.title, "summary": doc.summary, "notes": doc.notes, "tables": out, "sources": srcs}
