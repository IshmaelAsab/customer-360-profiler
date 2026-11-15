"""Minimal DAX client for the local Power BI Desktop engine (ADOMD via pythonnet).

Values come back with full precision: Decimal (Fixed Decimal / Currency) as decimal.Decimal,
Double as float, DateTime as datetime, text as str, BLANK as None.
"""
from __future__ import annotations

import decimal
import glob
import os
from pathlib import Path

import pandas as pd


def _desktop_bin() -> Path:
    import subprocess
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "(Get-Process PBIDesktop -ErrorAction Stop).Path"],
        capture_output=True, text=True, check=True).stdout.strip().splitlines()[0]
    return Path(out).parent


def find_port() -> int:
    """Port of the running Power BI Desktop engine (newest msmdsrv.port.txt)."""
    roots = [
        os.path.expandvars(r"%USERPROFILE%\Microsoft\Power BI Desktop Store App\AnalysisServicesWorkspaces"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Power BI Desktop\AnalysisServicesWorkspaces"),
    ]
    files = [f for r in roots for f in glob.glob(os.path.join(r, "*", "Data", "msmdsrv.port.txt"))]
    if not files:
        raise RuntimeError("Power BI Desktop does not appear to be running")
    newest = max(files, key=os.path.getmtime)
    raw = Path(newest).read_bytes()
    text = raw.decode("utf-16-le") if b"\x00" in raw else raw.decode("utf-8")
    return int("".join(ch for ch in text if ch.isdigit()))


class PbiClient:
    def __init__(self, port: int | None = None):
        import clr  # pythonnet
        clr.AddReference(str(_desktop_bin() / "Microsoft.PowerBI.AdomdClient.dll"))
        from Microsoft.AnalysisServices.AdomdClient import AdomdConnection  # type: ignore
        self.port = port or find_port()
        self.conn = AdomdConnection(f"Data Source=localhost:{self.port}")
        self.conn.Open()

    def close(self):
        self.conn.Close()

    @staticmethod
    def _convert(v):
        if v is None:
            return None
        if isinstance(v, (bool, int, float, str)):
            return v
        t = v.GetType().FullName
        if t == "System.DBNull":
            return None
        if t == "System.Decimal":
            return decimal.Decimal(v.ToString(System_Globalization_InvariantCulture()))
        if t == "System.Double" or t == "System.Single":
            return float(v)
        if t == "System.DateTime":
            return pd.Timestamp(v.ToString("yyyy-MM-ddTHH:mm:ss"))
        if t in ("System.Int64", "System.Int32", "System.Int16", "System.Byte"):
            return int(v)
        if t == "System.Boolean":
            return bool(v)
        return str(v)

    def query(self, dax: str, timeout_s: int = 600) -> pd.DataFrame:
        cmd = self.conn.CreateCommand()
        cmd.CommandText = dax
        cmd.CommandTimeout = timeout_s
        reader = cmd.ExecuteReader()
        cols = [reader.GetName(i) for i in range(reader.FieldCount)]
        rows = []
        while reader.Read():
            rows.append([self._convert(reader.GetValue(i)) for i in range(reader.FieldCount)])
        reader.Close()
        return pd.DataFrame(rows, columns=cols, dtype=object)


def System_Globalization_InvariantCulture():
    from System.Globalization import CultureInfo  # type: ignore
    return CultureInfo.InvariantCulture
