from __future__ import annotations

import io
import zipfile

import docx
import openpyxl

from megas.verification.engine import verify_artifact_bytes


def test_verify_all_artifact_formats_good_and_bad() -> None:
    # JSON
    assert all(c.status == "passed" for c in verify_artifact_bytes("a.json", b'{"ok": true}'))
    assert any(c.status == "failed" for c in verify_artifact_bytes("a.json", b'{bad'))
    # YAML
    assert all(c.status == "passed" for c in verify_artifact_bytes("a.yaml", b"a: 1\n"))
    # Python AST
    assert all(c.status == "passed" for c in verify_artifact_bytes("s.py", b"x = 1 + 2\n"))
    assert any(c.status == "failed" for c in verify_artifact_bytes("s.py", b"def broken(:\n"))
    # CSV
    assert all(c.status == "passed" for c in verify_artifact_bytes("t.csv", b"a,b\n1,2\n"))
    assert any(c.status == "failed" for c in verify_artifact_bytes("t.csv", b"a,b\n1,#DIV/0!\n"))
    # XLSX: uncached formula is flagged failed (graders read data_only=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Val", "Double"])
    ws.append([10, "=A2*2"])
    buf = io.BytesIO()
    wb.save(buf)
    assert any(c.status == "failed" and "uncached formula" in c.summary for c in verify_artifact_bytes("b.xlsx", buf.getvalue()))
    # XLSX: static numeric values pass cleanly
    wb_ok = openpyxl.Workbook()
    ws_ok = wb_ok.active
    ws_ok.append(["Val", "Double"])
    ws_ok.append([10, 20])
    buf_ok = io.BytesIO()
    wb_ok.save(buf_ok)
    assert all(c.status == "passed" for c in verify_artifact_bytes("b.xlsx", buf_ok.getvalue()))
    # XLSX: multi-sheet workbook with header-only sheet returns uncertain
    wb_ms = openpyxl.Workbook()
    ws1 = wb_ms.active
    ws1.title = "Items"
    ws1.append(["id", "val"])
    ws1.append(["i1", 10])
    ws2 = wb_ms.create_sheet("Segments")
    ws2.append(["seg_id", "len"])
    buf_ms = io.BytesIO()
    wb_ms.save(buf_ms)
    assert any(c.status == "uncertain" and "Segments" in c.summary for c in verify_artifact_bytes("ms.xlsx", buf_ms.getvalue()))
    ws.append(["Err", "#REF!"])
    buf2 = io.BytesIO()
    wb.save(buf2)
    assert any(c.status == "failed" for c in verify_artifact_bytes("b.xlsx", buf2.getvalue()))
    # DOCX
    d = docx.Document()
    d.add_paragraph("Executive Summary")
    d.add_paragraph("Verified engineering calculation.")
    dbuf = io.BytesIO()
    d.save(dbuf)
    assert all(c.status == "passed" for c in verify_artifact_bytes("m.docx", dbuf.getvalue(), required_sections=["Executive Summary"]))
    assert any(c.status == "failed" for c in verify_artifact_bytes("m.docx", dbuf.getvalue(), required_sections=["Missing Section"]))
    # ZIP: clean archive passes; .keep junk, nested self-zip, and inner bad xlsx fail
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("calc.txt", "ok")
    assert all(c.status == "passed" for c in verify_artifact_bytes("p.zip", zbuf.getvalue()))
    zjunk = io.BytesIO()
    with zipfile.ZipFile(zjunk, "w") as zf:
        zf.writestr(".keep", "")
        zf.writestr("calc.txt", "ok")
    assert any(c.status == "failed" and "junk" in c.summary for c in verify_artifact_bytes("submission.zip", zjunk.getvalue()))
    zself = io.BytesIO()
    with zipfile.ZipFile(zself, "w") as zf:
        zf.writestr("submission.zip", b"nested")
        zf.writestr("calc.txt", "ok")
    assert any(c.status == "failed" and "nests itself" in c.summary for c in verify_artifact_bytes("submission.zip", zself.getvalue()))
    zxlsx = io.BytesIO()
    with zipfile.ZipFile(zxlsx, "w") as zf:
        zf.writestr("conveyance.xlsx", buf.getvalue())
    assert any(c.status == "failed" and "uncached formula" in c.summary for c in verify_artifact_bytes("submission.zip", zxlsx.getvalue()))
    # IFC good vs duplicate GUID vs backslash-escaped quote vs dangling ref
    ifc_ok = b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROJECT('1234567890123456789012');\nENDSEC;\nEND-ISO-10303-21;\n"
    ifc_dup = b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROJECT('1234567890123456789012');\n#2=IFCSITE('1234567890123456789012');\nENDSEC;\nEND-ISO-10303-21;\n"
    ifc_bs = b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROPERTYSINGLEVALUE('json',$,IFCLABEL('{\\\"a\\\":1}'),$);\nENDSEC;\nEND-ISO-10303-21;\n"
    ifc_dang = b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCSITE('1234567890123456789012',#99);\nENDSEC;\nEND-ISO-10303-21;\n"
    assert all(c.status == "passed" for c in verify_artifact_bytes("m.ifc", ifc_ok))
    assert any(c.status == "failed" for c in verify_artifact_bytes("m.ifc", ifc_dup))
    assert any(c.status == "failed" and "backslash" in c.summary for c in verify_artifact_bytes("m.ifc", ifc_bs))
    assert any(c.status == "failed" and "dangling" in c.summary for c in verify_artifact_bytes("m.ifc", ifc_dang))
    # DXF
    dxf = b"0\nSECTION\n2\nTABLES\n0\nLAYER\n2\nWALLS\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n0\nLINE\n0\nENDSEC\n0\nEOF\n"
    assert all(c.status == "passed" for c in verify_artifact_bytes("p.dxf", dxf))
    # Empty file
    assert any(c.status == "failed" for c in verify_artifact_bytes("empty.md", b""))
    # Unspecialized binary returns uncertain, NEVER passed for format!
    res_bin = verify_artifact_bytes("blob.bin", b"\x00\x01\x02")
    assert any(c.status == "uncertain" for c in res_bin)


def test_zip_multi_failure_corrupt_docx_junk_and_nested_zip() -> None:
    # Build a synthetic corrupt DOCX (unescaped '&' inside word/document.xml)
    bad_docx = io.BytesIO()
    with zipfile.ZipFile(bad_docx, "w") as dzf:
        dzf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        dzf.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        dzf.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>A & B</w:t></w:r></w:p></w:body></w:document>')

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as zf:
        zf.writestr(".keep", "")
        zf.writestr("~$temp.xlsx", "lock")
        zf.writestr("__pycache__/mod.pyc", b"\x00")
        zf.writestr("submission.zip", b"not-a-zip")
        zf.writestr("corrupt_other.zip", b"still-not-a-zip")
        zf.writestr("empty_other.zip", b"")
        zf.writestr("specs/bad.docx", bad_docx.getvalue())
        zf.writestr("ok.md", "# Report\n\nComplete synthetic text.")
    checks = verify_artifact_bytes("submission.zip", bundle.getvalue())
    zip_check = next(c for c in checks if c.check_id.endswith(":zip"))
    assert zip_check.status == "failed"
    for needle in ("junk", "~$temp.xlsx", "mod.pyc", "nests itself", "corrupt_other.zip", "empty_other.zip", "bad.docx", "XMLSyntaxError"):
        assert needle in zip_check.summary, f"missing {needle!r} in {zip_check.summary!r}"

    # Nested ZIP past depth limit reports uncertain rather than recursing forever
    deep = io.BytesIO()
    with zipfile.ZipFile(deep, "w") as zf:
        zf.writestr("leaf.txt", "ok")
    mid = io.BytesIO()
    with zipfile.ZipFile(mid, "w") as zf:
        zf.writestr("deep.zip", deep.getvalue())
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as zf:
        zf.writestr("mid.zip", mid.getvalue())
    outer_check = next(c for c in verify_artifact_bytes("outer.zip", outer.getvalue()) if c.check_id.endswith(":zip"))
    assert outer_check.status == "uncertain" and "depth limit" in outer_check.summary


def test_xlsx_uncached_total_xlsm_template_and_libreoffice_recalc(monkeypatch) -> None:
    from megas.verification import engine

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Input", "Output"])
    for r in range(2, 9):
        ws.append([r, f"=A{r}*10"])
    buf = io.BytesIO()
    wb.save(buf)

    for fname in ("calc.xlsx", "calc.xlsm"):
        checks = verify_artifact_bytes(fname, buf.getvalue())
        xchk = next(c for c in checks if c.check_id.endswith(":xlsx"))
        assert xchk.status == "failed"
        assert "7 uncached formula value(s)" in xchk.summary
        assert "UserInstallation=" in xchk.summary

    # Graceful failure when LibreOffice is absent
    monkeypatch.setattr(engine, "find_libreoffice_binary", lambda: None)
    out_none, msg_none = engine.recalculate_xlsx_bytes(buf.getvalue())
    assert out_none is None and "not installed" in msg_none
    monkeypatch.undo()

    if engine.find_libreoffice_binary():
        recalced, status = engine.recalculate_xlsx_bytes(buf.getvalue())
        assert status == "ok" and recalced is not None
        assert all(c.status == "passed" for c in verify_artifact_bytes("calc.xlsx", recalced))

    # Template checks: missing sheet, missing header, header-only sheet, clean match
    tpl = openpyxl.Workbook()
    t1 = tpl.active
    t1.title = "Items"
    t1.append(["ID", "Load kW", "Source Doc"])
    t1.append(["EX-1", 10, "example.pdf"])
    t2 = tpl.create_sheet("Summary")
    t2.append(["Metric", "Value"])
    tbuf = io.BytesIO()
    tpl.save(tbuf)

    bad_out = openpyxl.Workbook()
    b1 = bad_out.active
    b1.title = "Items"
    b1.append(["ID", "Wrong Col"])
    bbuf = io.BytesIO()
    bad_out.save(bbuf)
    tchecks = engine.verify_xlsx_against_template("out.xlsx", bbuf.getvalue(), "tpl.xlsx", tbuf.getvalue())
    by_id = {c.check_id.rpartition(":")[2]: c for c in tchecks}
    assert by_id["template_sheets"].status == "failed" and "Summary" in by_id["template_sheets"].summary
    assert by_id["template_headers"].status == "failed" and "load kw" in by_id["template_headers"].summary
    assert by_id["template_rows"].status == "uncertain" and "Items" in by_id["template_rows"].summary

    good_out = openpyxl.Workbook()
    g1 = good_out.active
    g1.title = "Items"
    g1.append(["id", " load  kw ", "Source Doc"])
    g1.append(["U-1", 25, "basis.pdf"])
    g2 = good_out.create_sheet("Summary")
    g2.append(["Metric", "Value"])
    g2.append(["Total", 25])
    gbuf = io.BytesIO()
    good_out.save(gbuf)
    gchecks = engine.verify_xlsx_against_template("out.xlsx", gbuf.getvalue(), "tpl.xlsx", tbuf.getvalue())
    assert len(gchecks) == 1 and gchecks[0].status == "passed"


def test_ifc_multiline_missing_semicolon_and_escaped_quotes() -> None:
    from matterpkg.packages.handlers import inspect_ifc_step

    valid_ml = (
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
        "/* header comment */\n"
        "#1=IFCPROJECT(\n  '1234567890123456789012',\n  'Owner''s Site');\n"
        "ENDSEC;\nEND-ISO-10303-21;\n"
    )
    assert inspect_ifc_step(valid_ml)["status"] == "passed"

    missing_semi = (
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
        "#1=IFCPROJECT('1234567890123456789012')\n"
        "ENDSEC;\nEND-ISO-10303-21;\n"
    )
    res_semi = inspect_ifc_step(missing_semi)
    assert res_semi["status"] == "failed" and any("semicolon" in e for e in res_semi["syntax_errors"])

    paired_bs_sq = (
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
        "#1=IFCPROPERTYSINGLEVALUE('n',$,IFCLABEL('a\\'b\\'c'),$);\n"
        "ENDSEC;\nEND-ISO-10303-21;\n"
    )
    res_sq = inspect_ifc_step(paired_bs_sq)
    assert res_sq["status"] == "failed" and any("backslash" in e for e in res_sq["syntax_errors"])
