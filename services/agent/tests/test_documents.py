"""T-DOC-01 .. T-DOC-14: typed tables, bounded edits, DOCX rendering and verification, versions, provenance."""

import hashlib
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document as Docx
from docx.oxml.ns import qn

from raven_agent.db import connect, migrate
from raven_agent.doc_tools import DocumentTools, norm_url
from raven_agent.documents.docx_render import RenderError, verify, write_docx
from raven_agent.documents.model import Ambiguous, DocError, Document, apply, display, new_document, totals
from raven_agent.documents.store import DocumentStore
from raven_agent.store import Store

DELL = "https://www.dell.com/en-in/shop/xps-13"
APPLE = "https://www.apple.com/in/macbook-air/"

COLUMNS = [
    {"key": "model", "name": "Model"},
    {"key": "price", "name": "Price", "type": "currency", "currency": "INR"},
    {"key": "weight", "name": "Weight", "type": "number", "unit": "kg"},
    {"key": "battery", "name": "Battery life", "type": "duration", "unit": "hours"},
]


def sample() -> Document:
    return new_document("Laptop comparison", [{
        "title": "Three laptops", "columns": COLUMNS, "totals": ["price"],
        "rows": [
            {"model": {"value": "Dell XPS 13", "source": DELL}, "price": {"value": "₹1,20,000", "source": DELL}, "weight": 1.19},
            {"model": {"value": "MacBook Air", "source": APPLE}, "price": {"status": "unknown"},
             "weight": {"value": 1.24, "status": "inferred", "note": "similar model"}, "battery": {"value": 18, "source": APPLE}},
            {"model": "ThinkPad X1", "price": 0},
        ]}], summary="Three laptops compared.")


@pytest.fixture
def docs(tmp_path):
    conn = connect(tmp_path / "r.db")
    migrate(conn)
    st = Store(conn)
    chat_id = st.create_chat("t")["id"]
    for task in ("task_x", "task_y"):  # real tasks: versions reference the task that made them
        conn.execute("INSERT INTO tasks (id, chat_id, goal, status, created_at, updated_at) VALUES (?, ?, 'g', 'running', 'now', 'now')",
                     (task, chat_id))
    return DocumentStore(st, tmp_path), chat_id, st


# ---- model -------------------------------------------------------------------------------------------------

def test_typed_values_and_explicit_unknowns():
    doc = sample()
    t = doc.tables[0]
    dell, mac, tp = t.rows
    assert dell.cells["price"].value == 120000  # "₹1,20,000" parsed, number kept exactly
    assert mac.cells["price"].status == "unknown" and mac.cells["price"].value is None
    assert tp.cells["price"].value == 0 and tp.cells["price"].status == "known"  # zero is not unknown
    assert dell.cells["battery"].status == "unknown"  # omitted column => explicit unknown, never blank
    cols = {c.key: c for c in t.columns}
    assert display(cols["price"], dell.cells["price"]) == "INR 120,000"
    assert display(cols["price"], mac.cells["price"]) == "Unknown"
    assert display(cols["price"], tp.cells["price"]) == "INR 0"
    assert display(cols["weight"], mac.cells["weight"]) == "1.24 kg (inferred)"
    assert display(cols["battery"], mac.cells["battery"]) == "18 hours"
    assert [r.row_id for r in t.rows] == ["r1", "r2", "r3"]


@pytest.mark.parametrize("column,value", [
    ({"key": "p", "name": "P", "type": "currency", "currency": "INR"}, "twelve"),
    ({"key": "d", "name": "D", "type": "duration", "unit": "days"}, -3),
    ({"key": "d", "name": "D", "type": "date"}, "12/01/2026"),
    ({"key": "u", "name": "U", "type": "url"}, "javascript:alert(1)"),
])
def test_values_are_validated_per_column(column, value):
    with pytest.raises(DocError):
        new_document("x", [{"columns": [column], "rows": [{column["key"]: value}]}])


@pytest.mark.parametrize("column", [
    {"key": "p", "name": "P", "type": "currency"},  # no currency code
    {"key": "d", "name": "D", "type": "duration"},  # no unit
    {"key": "Bad Key", "name": "B"},
])
def test_column_definitions_are_validated(column):
    with pytest.raises(Exception):
        new_document("x", [{"columns": [column], "rows": []}])


def test_update_by_match_and_new_versions_are_separate_objects():
    doc = sample()
    new, summary = apply(doc, "update_cell", {"match": {"model": "macbook air"}, "column": "price", "value": "99,900"})
    assert summary == "t1: r2.price: Unknown -> INR 99,900"
    assert doc.tables[0].rows[1].cells["price"].status == "unknown"  # original untouched
    assert new.tables[0].rows[1].cells["price"].value == 99900


def test_ambiguous_row_is_refused_with_candidates():
    doc = sample()
    with pytest.raises(Ambiguous) as ei:
        apply(doc, "update_cell", {"match": {"model": "a"}, "column": "price", "value": 1})
    assert {c["row_id"] for c in ei.value.detail["candidates"]} == {"r2", "r3"}
    # An exact match wins over partial ones.
    doc2 = new_document("x", [{"columns": [{"key": "n", "name": "N"}], "rows": [{"n": "Air"}, {"n": "MacBook Air"}]}])
    _, summary = apply(doc2, "remove_row", {"match": {"n": "air"}})
    assert summary == "t1: removed row r1"


def test_sort_add_remove_columns_totals_and_stable_row_ids():
    doc = sample()
    doc, _ = apply(doc, "sort", {"column": "price", "order": "desc"})
    assert [r.row_id for r in doc.tables[0].rows] == ["r1", "r3", "r2"]  # unknown last
    doc, _ = apply(doc, "add_column", {"column_def": {"key": "ram", "name": "RAM", "type": "number", "unit": "GB"}})
    assert all(r.cells["ram"].status == "unknown" for r in doc.tables[0].rows)
    doc, _ = apply(doc, "remove_row", {"row_id": "r3"})
    doc, _ = apply(doc, "add_row", {"cells": {"model": "Surface Laptop", "price": 110000}})
    assert [r.row_id for r in doc.tables[0].rows][-1] == "r4"  # ids are never reused
    doc, _ = apply(doc, "remove_column", {"column": "weight"})
    assert "weight" not in doc.tables[0].rows[0].cells
    t = totals(doc.tables[0])
    assert t["price"] == {"sum": 230000, "unknown": 1}
    with pytest.raises(DocError):
        apply(doc, "set_totals", {"columns": ["model"]})


# ---- DOCX ---------------------------------------------------------------------------------------------------

def test_docx_contains_a_real_table_matching_the_model(tmp_path):
    doc = sample()
    path = tmp_path / "out.docx"
    sha = write_docx(doc, path, version=1)
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert not list(tmp_path.glob("*.tmp"))  # atomic: no temp file left behind
    d = Docx(str(path))
    assert len(d.tables) == 1
    rows = [[c.text for c in r.cells] for r in d.tables[0].rows]
    assert rows[0] == ["Model", "Price", "Weight", "Battery life"]
    assert rows[1][0] == "Dell XPS 13 [1]" and rows[1][1] == "INR 120,000 [1]"
    assert rows[2][1] == "Unknown" and rows[2][2] == "1.24 kg (inferred)" and rows[2][3] == "18 hours [2]"
    assert rows[3][1] == "INR 0"
    assert rows[4][0] == "Total" and rows[4][1] == "INR 120,000 (excludes 1 unknown)"
    assert d.tables[0].rows[0].cells[0].paragraphs[0].runs[0].bold
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Sources" in text and "Unknown: not found in the sources consulted" in text
    xml = d.part.rels
    assert {r.target_ref for r in xml.values() if r.reltype.endswith("/hyperlink")} == {DELL, APPLE}


def test_verification_rejects_a_file_that_does_not_match(tmp_path):
    doc = sample()
    path = tmp_path / "out.docx"
    write_docx(doc, path, version=1)
    other, _ = apply(doc, "update_cell", {"row_id": "r1", "column": "model", "value": "Something else"})
    with pytest.raises(RenderError):
        verify(path, other)


# ---- store and versions --------------------------------------------------------------------------------------

def test_versions_are_immutable_and_files_are_kept(docs):
    ds, chat_id, _ = docs
    v1 = ds.create(chat_id, None, sample())
    v1_bytes = (ds.root / v1["file_path"]).read_bytes()
    doc2, summary = apply(ds.document(v1["id"]), "update_cell", {"match": {"model": "MacBook Air"}, "column": "price", "value": 99900})
    v2 = ds.save_version(v1["id"], None, doc2, summary)
    assert v2["version"] == 2 and [v["version"] for v in v2["versions"]] == [1, 2]
    assert (ds.root / v1["file_path"]).read_bytes() == v1_bytes  # the original is preserved
    assert ds.get(v1["id"], 1)["model"]["tables"][0]["rows"][1]["cells"]["price"]["status"] == "unknown"
    assert ds.file_ok(v2)
    (ds.root / v2["file_path"]).write_bytes(b"tampered")
    assert not ds.file_ok(ds.get(v1["id"]))
    assert ds.list_for_chat(chat_id)[0]["tables"][0]["rows"] == 3


# ---- tools and provenance --------------------------------------------------------------------------------------

def test_sources_must_have_been_observed(docs):
    ds, chat_id, _ = docs
    tools = DocumentTools(ds, chat_id, "task_x")
    table = {"columns": [{"key": "m", "name": "M"}], "rows": [{"m": {"value": "Dell", "source": DELL}}]}
    out = tools.execute("create_document", {"title": "x", "tables": [table]}, visited=set())
    assert out["error"]["code"] == "unverified_source"
    assert ds.list_for_chat(chat_id) == []
    out = tools.execute("create_document", {"title": "x", "tables": [table]}, visited={norm_url(DELL + "#specs")})
    assert out["status"] == "succeeded" and out["version"] == 1
    # record_findings applies the same rule.
    bad = tools.execute("record_findings", {"findings": [{"item": "a", "field": "b", "value": 1, "source": APPLE}]}, visited=set())
    assert bad["error"]["code"] == "unverified_source"


def test_edits_may_reuse_existing_sources_and_report_ambiguity(docs):
    ds, chat_id, _ = docs
    info = ds.create(chat_id, None, sample())
    tools = DocumentTools(ds, chat_id, "task_y")
    out = tools.execute("edit_table", {"document_id": info["id"], "op": "update_cell", "match": {"model": "Dell"},
                                       "column": "weight", "cell": {"value": 1.2, "source": DELL}}, visited=set())
    assert out["status"] == "succeeded" and out["version"] == 2
    out = tools.execute("edit_table", {"document_id": info["id"], "op": "update_cell", "match": {"model": "a"},
                                       "column": "price", "cell": {"value": 5, "source": "user"}}, visited=set())
    assert out["status"] == "ambiguous" and len(out["candidates"]) == 2
    assert tools.changed[info["id"]]["version"] == 2
    read = tools.execute("read_document", {"document_id": info["id"]}, visited=set())
    assert read["model"]["tables"][0]["rows"][0]["cells"]["weight"]["value"] == 1.2


def test_documents_are_scoped_to_their_chat(docs):
    ds, chat_id, st = docs
    info = ds.create(chat_id, None, sample())
    other = st.create_chat("other")["id"]
    out = DocumentTools(ds, other, "t").execute("read_document", {"document_id": info["id"]}, visited=set())
    assert out["error"]["code"] == "not_found"


def test_word_table_has_header_band_and_keeps_rows_intact(tmp_path):
    path = tmp_path / "report.docx"
    write_docx(sample(), path, version=1)
    rows = Docx(str(path)).tables[0].rows
    assert rows[0].cells[0]._tc.tcPr.find(qn("w:shd")) is not None
    assert all(row._tr.trPr.find(qn("w:cantSplit")) is not None for row in rows)


def test_workbook_tool_builds_native_table_totals_and_chart_and_preserves_versions(docs):
    ds, chat_id, _ = docs
    tools = DocumentTools(ds, chat_id, "task_x")
    draft = {"title": "Operations budget", "tables": [{
        "title": "Budget", "columns": COLUMNS, "totals": ["price"],
        "chart": {"category": "model", "value": "price", "type": "column"},
        "rows": [{"model": "=1+1", "price": 125}, {"model": "Other", "price": {"status": "unknown"}}],
    }]}
    result = tools.execute("create_workbook", draft, visited=set())
    assert result["status"] == "succeeded"
    doc_id = result["document_id"]
    info = ds.get(doc_id)
    assert info["format"] == "xlsx" and info["file_path"].endswith(".xlsx")
    assert ds.list_for_chat(chat_id)[0]["format"] == "xlsx"
    path = ds.abs_path(info)
    first = path.read_bytes()
    with ZipFile(path) as z:
        doc = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        assert doc.find(".//{*}pane").get("state") == "frozen"
        formulas = [f.text for f in doc.findall(".//{*}f")]
        assert len(formulas) == 1 and formulas[0].startswith("SUBTOTAL(109,")
        assert b"=1+1" in z.read("xl/sharedStrings.xml")
        assert doc.find(".//{*}c[@r='B5']/{*}v").text == "125"
        native_table = ET.fromstring(z.read("xl/tables/table1.xml"))
        assert native_table.find(".//{*}autoFilter") is not None
        assert "xl/charts/chart1.xml" in z.namelist()
    edited = tools.execute("edit_table", {
        "document_id": doc_id, "op": "update_cell", "row_id": "r1", "column": "price", "value": 200,
    }, visited=set())
    assert edited["version"] == 2
    assert ds.get(doc_id)["file_path"].endswith("-v2.xlsx")
    assert path.read_bytes() == first


# ---- API -------------------------------------------------------------------------------------------------------

def test_act_request_creates_and_later_revises_a_document(tmp_path):
    from fastapi.testclient import TestClient

    from raven_agent.app import create_app
    from raven_agent.config import Settings

    from .test_agent_loop import ScriptedProvider

    table = {"columns": [{"key": "supplier", "name": "Supplier"},
                         {"key": "price", "name": "Price", "type": "currency", "currency": "INR"}],
             "rows": [{"supplier": {"value": "Acme", "source": "user"}, "price": {"value": 12000, "source": "user"}},
                      {"supplier": {"value": "Globex", "source": "user"}, "price": {"status": "unknown"}}]}
    provider = ScriptedProvider([
        [("create_document", {"title": "Supplier quotes", "tables": [table]})],
        "Created **Supplier quotes** v1. Globex price is unknown.",
        [("edit_table", {"document_id": "PLACEHOLDER", "op": "update_cell", "match": {"supplier": "Globex"},
                         "column": "price", "cell": {"value": 11500, "source": "user"}})],
        "Updated Globex to INR 11,500 (v2).",
    ])
    settings = Settings(data_dir=tmp_path, provider="offline_fixture")
    app = create_app(settings, provider=provider)
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as http:
        chat = http.post("/chats", json={}).json()
        r1 = http.post(f"/chats/{chat['id']}/messages", json={"text": "Make a table: Acme 12000, Globex unknown"}).json()
        assert r1["artifacts"][0]["version"] == 1 and r1["browser_steps"] == 0
        doc_id = r1["artifacts"][0]["id"]
        provider.turns[0][0] = ("edit_table", {**provider.turns[0][0][1], "document_id": doc_id})
        r2 = http.post(f"/chats/{chat['id']}/messages", json={"text": "Globex is 11500"}).json()
        assert r2["artifacts"] == [{"id": doc_id, "version": 2, "title": "Supplier quotes"}]
        # The second turn saw the chat's documents in its system prompt.
        assert doc_id in provider.requests[-2].system
        listed = http.get(f"/chats/{chat['id']}/documents").json()
        assert listed[0]["version"] == 2 and listed[0]["tables"][0]["rows"] == 2
        info = http.get(f"/documents/{doc_id}").json()
        assert info["file_ok"] and info["abs_path"].endswith("supplier-quotes-v2.docx")
        assert info["model"]["tables"][0]["rows"][1]["cells"]["price"]["value"] == 11500
        v1 = http.get(f"/documents/{doc_id}", params={"version": 1}).json()
        assert v1["model"]["tables"][0]["rows"][1]["cells"]["price"]["status"] == "unknown"
        assert http.get("/documents/d_nope").status_code == 404


def test_preview_uses_the_same_texts_as_the_docx(tmp_path):
    from raven_agent.documents.model import preview

    doc = sample()
    path = tmp_path / "p.docx"
    write_docx(doc, path, version=1)
    word = [[c.text for c in r.cells] for r in Docx(str(path)).tables[0].rows]
    pv = preview(doc)["tables"][0]
    assert pv["columns"] == word[0]
    for prow, wrow in zip(pv["rows"], word[1:]):
        for cell, wtext in zip(prow["cells"], wrow):
            marker = f" [{cell['source']}]" if cell["source"] else (" [user]" if cell["user"] else "")
            assert cell["text"] + marker == wtext
    assert pv["totals"][1] == word[-1][1]
    assert preview(doc)["sources"] == [DELL, APPLE]


def test_edit_asks_before_ignoring_changes_made_outside_raven(docs):
    ds, chat_id, _ = docs
    info = ds.create(chat_id, None, sample())
    (ds.root / info["file_path"]).write_bytes(b"edited in Word")
    tools = DocumentTools(ds, chat_id, "task_x")
    args = {"document_id": info["id"], "op": "update_cell", "row_id": "r1", "column": "weight", "value": 1.3}
    out = tools.execute("edit_table", args, visited=set())
    assert out["status"] == "needs_confirmation" and out["error"]["code"] == "file_changed_outside_raven"
    assert ds.get(info["id"])["version"] == 1
    out = tools.execute("edit_table", {**args, "confirm_external_change": True}, visited=set())
    assert out["status"] == "succeeded" and out["version"] == 2
    assert (ds.root / info["file_path"]).read_bytes() == b"edited in Word"  # the user's edited file is kept


def test_year_columns_are_not_digit_grouped():
    doc = new_document("x", [{"columns": [{"key": "y", "name": "Year", "type": "year"}, {"key": "n", "name": "N", "type": "number"}],
                              "rows": [{"y": "1610", "n": 1610}]}])
    cols = {c.key: c for c in doc.tables[0].columns}
    row = doc.tables[0].rows[0]
    assert display(cols["y"], row.cells["y"]) == "1610" and row.cells["y"].value == 1610
    assert display(cols["n"], row.cells["n"]) == "1,610"
    with pytest.raises(DocError):
        new_document("x", [{"columns": [{"key": "y", "name": "Year", "type": "year"}], "rows": [{"y": "around 1600"}]}])
