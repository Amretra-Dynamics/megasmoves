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
    # XLSX good vs formula error
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Val", "Double"])
    ws.append([10, "=A2*2"])
    buf = io.BytesIO()
    wb.save(buf)
    assert all(c.status == "passed" for c in verify_artifact_bytes("b.xlsx", buf.getvalue()))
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
    # ZIP
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("calc.txt", "ok")
    assert all(c.status == "passed" for c in verify_artifact_bytes("p.zip", zbuf.getvalue()))
    # IFC good vs duplicate GUID
    ifc_ok = b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROJECT('1234567890123456789012');\nENDSEC;\nEND-ISO-10303-21;\n"
    ifc_dup = b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROJECT('1234567890123456789012');\n#2=IFCSITE('1234567890123456789012');\nENDSEC;\nEND-ISO-10303-21;\n"
    assert all(c.status == "passed" for c in verify_artifact_bytes("m.ifc", ifc_ok))
    assert any(c.status == "failed" for c in verify_artifact_bytes("m.ifc", ifc_dup))
    # DXF
    dxf = b"0\nSECTION\n2\nTABLES\n0\nLAYER\n2\nWALLS\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n0\nLINE\n0\nENDSEC\n0\nEOF\n"
    assert all(c.status == "passed" for c in verify_artifact_bytes("p.dxf", dxf))
    # Empty file
    assert any(c.status == "failed" for c in verify_artifact_bytes("empty.md", b""))
    # Unspecialized binary returns uncertain, NEVER passed for format!
    res_bin = verify_artifact_bytes("blob.bin", b"\x00\x01\x02")
    assert any(c.status == "uncertain" for c in res_bin)
