r"""Regenerates _Data\raw\_manifest.csv for every .tsv file offline (no database).
Run: .venv\Scripts\python.exe _Data\build_manifest.py"""
import csv, hashlib, datetime
from pathlib import Path
RAW = Path(__file__).parent / "raw"
rows = []
for f in sorted(RAW.glob("*.tsv")):
    h = hashlib.sha256(); n = 0
    with f.open("rb") as fh:
        header = fh.readline(); h.update(header)
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk); n += chunk.count(b"\n")
    cols = header.decode("utf-8-sig").rstrip("\r\n").split("\t")
    rows.append({"table": f.stem, "file": f.name, "rows": n, "columns": len(cols), "bytes": f.stat().st_size,
                 "sha256": h.hexdigest().upper(),
                 "modified_utc": datetime.datetime.fromtimestamp(f.stat().st_mtime, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S")})
with (RAW / "_manifest.csv").open("w", newline="", encoding="utf-8") as out:
    w = csv.DictWriter(out, fieldnames=list(rows[0]), quoting=csv.QUOTE_ALL); w.writeheader(); w.writerows(rows)
for r in rows: print(f"{r['table']:<12}{r['rows']:>10,}{r['columns']:>5}")
