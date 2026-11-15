"""Build and execute notebooks from their sources in nbsrc\\ (percent format: '# %%' code cells,
'# %% [markdown]' markdown cells). Each notebook runs in a fresh kernel; outputs are embedded.

    ..\\.venv\\Scripts\\python.exe run_notebooks.py                 # all notebooks, in order
    ..\\.venv\\Scripts\\python.exe run_notebooks.py 01 04          # selected notebooks
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import nbformat as nbf
from nbclient import NotebookClient

import os
# Use this project's .venv kernel (kernelspec 'c360' installed with --sys-prefix), never a user-level 'python3'
os.environ["JUPYTER_PATH"] = str(Path(sys.prefix) / "share" / "jupyter") + os.pathsep + os.environ.get("JUPYTER_PATH", "")
KERNEL = "c360"

HERE = Path(__file__).parent
SRC = HERE / "nbsrc"


def to_notebook(src: Path) -> nbf.NotebookNode:
    text = src.read_text(encoding="utf-8")
    parts = re.split(r"^# %%(.*)$", text, flags=re.M)
    cells = []
    for i in range(1, len(parts), 2):
        header, body = parts[i], parts[i + 1].strip("\n")
        if "[markdown]" in header:
            md = "\n".join(line[2:] if line.startswith("# ") else line.lstrip("#") for line in body.splitlines())
            cells.append(nbf.v4.new_markdown_cell(md.strip()))
        elif body.strip():
            cells.append(nbf.v4.new_code_cell(body))
    return nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "c360", "display_name": "Python (customer-360 .venv)"}})


def run(src: Path) -> tuple[str, float, int, str]:
    """Execute one notebook. A failing notebook is still saved (with the error in place) so a stale earlier
    version can never be mistaken for a fresh run; the failure is returned instead of raised."""
    nb = to_notebook(src)
    t0 = time.time()
    status = "ok"
    try:
        NotebookClient(nb, timeout=3600, kernel_name=KERNEL, resources={"metadata": {"path": str(HERE)}}).execute()
    except Exception as e:  # CellExecutionError and others
        status = f"FAILED: {type(e).__name__}: {str(e).strip().splitlines()[-1][:160]}"
    out = HERE / f"{src.stem}.ipynb"
    nbf.write(nb, out)
    warnings = sum(1 for c in nb.cells if c.cell_type == "code" for o in c.get("outputs", [])
                   if o.get("output_type") == "stream" and o.get("name") == "stderr")
    return out.name, time.time() - t0, warnings, status


if __name__ == "__main__":
    wanted = sys.argv[1:]
    failed = []
    for src in sorted(SRC.glob("[0-9][0-9]_*.py")):
        if wanted and src.stem[:2] not in wanted:
            continue
        name, secs, warn, status = run(src)
        print(f"{name:<45} {secs:7.1f}s  stderr outputs: {warn}  {status}", flush=True)
        if status != "ok":
            failed.append(name)
    if failed:
        print(f"FAILED NOTEBOOKS: {failed}", flush=True)
        sys.exit(1)
