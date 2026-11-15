<#
  Extract SQLBook source tables to _Data\raw\ as UTF-8, tab-separated files (.tsv) with a header row,
  plus _manifest.csv (rows, columns, bytes, SHA-256). Uses SQL Server's bcp (fast); Windows authentication.
  Run:  double-click run_extract.cmd
#>
param(
    [string]$Server   = "localhost",
    [string]$Database = "SQLBook",
    [string]$OutDir   = (Join-Path $PSScriptRoot "raw")
)
$ErrorActionPreference = "Stop"
# 2026-11-15: all source tables for the Customer 360 solution (manifest also rebuildable offline with build_manifest.py)
$tables = @("Calendar","Campaigns","Customers","OrderLines","Orders","Products","Subscribers","ZipCensus","ZipCounty")
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$bcp = (Get-Command bcp.exe -ErrorAction SilentlyContinue).Source
if (-not $bcp) { throw "bcp.exe not found. Install 'SQL Server Command Line Utilities' or tell Claude." }
Write-Host "Using $bcp" -ForegroundColor Cyan
$utf8 = New-Object System.Text.UTF8Encoding($false)
$conn = New-Object System.Data.SqlClient.SqlConnection("Server=$Server;Database=$Database;Integrated Security=True;TrustServerCertificate=True")
$conn.Open()
$manifest = @()
$start = Get-Date
foreach ($t in $tables) {
    $file = Join-Path $OutDir "$t.tsv"
    $part = "$file.part"
    # header from column metadata, in table order
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = "SELECT name FROM sys.columns WHERE object_id = OBJECT_ID('dbo.[$t]') ORDER BY column_id"
    $r = $cmd.ExecuteReader(); $cols = @(); while ($r.Read()) { $cols += $r.GetString(0) }; $r.Close()
    # data via bcp: UTF-8 (-C 65001), tab field terminator, LF row terminator
    $out = & $bcp "SELECT * FROM [$Database].dbo.[$t]" queryout $part -c -C 65001 -t "\t" -r "\n" -S $Server -T 2>&1   # bcp writes CRLF row ends; the header line matches
    if ($LASTEXITCODE -ne 0) { $out | Write-Host; throw "bcp failed for $t" }
    $rows = 0; foreach ($line in $out) { if ("$line" -match '^(\d+) rows copied') { $rows = [int64]$Matches[1] } }
    # header + data into the final file
    $fs = [System.IO.File]::Create($file)
    $hdr = $utf8.GetBytes(([string]::Join("`t", $cols)) + "`r`n"); $fs.Write($hdr, 0, $hdr.Length)
    $in = [System.IO.File]::OpenRead($part); $in.CopyTo($fs); $in.Close(); $fs.Close()
    Remove-Item $part
    $hash = (Get-FileHash $file -Algorithm SHA256).Hash
    $manifest += [pscustomobject]@{ table = $t; file = "$t.tsv"; rows = $rows; columns = $cols.Count; bytes = (Get-Item $file).Length; sha256 = $hash; extracted_utc = (Get-Date).ToUniversalTime().ToString("s") }
    Write-Host ("{0}: {1:N0} rows, {2} columns" -f $t, $rows, $cols.Count) -ForegroundColor Green
}
$conn.Close()
$manifest | Export-Csv (Join-Path $OutDir "_manifest.csv") -NoTypeInformation -Encoding UTF8
Write-Host ("Done in {0:N1} minutes. Files in {1}" -f ((Get-Date) - $start).TotalMinutes, $OutDir) -ForegroundColor Cyan
