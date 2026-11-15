"""Full refresh of named tables in the open Power BI Desktop model via TMSL (no client timeout).

    ..\\.venv\\Scripts\\python.exe refresh_tables.py Orders Customers ...
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_DaxValidation"))
from pbi_client import PbiClient  # noqa: E402

tables = sys.argv[1:]
c = PbiClient()
db = c.query("SELECT [CATALOG_NAME] FROM $SYSTEM.DBSCHEMA_CATALOGS").iloc[0, 0]
tmsl = {"refresh": {"type": "full", "objects": [{"database": db, "table": t} for t in tables]}}
cmd = c.conn.CreateCommand()
cmd.CommandText = json.dumps(tmsl)
cmd.CommandTimeout = 0
t0 = time.time()
cmd.ExecuteNonQuery()
print(f"refreshed {tables} in {time.time() - t0:.0f}s")
print(c.query("EVALUATE SELECTCOLUMNS ( INFO.PARTITIONS (), \"Partition\", [Name], \"Refreshed\", [RefreshedTime] )").to_string())
