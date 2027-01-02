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
