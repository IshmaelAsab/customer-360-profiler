<#
  Opens a generated .docx in a private Word instance, updates the TOC and all fields, saves,
  and optionally exports a PDF. Refuses to run if Word is already open (so no user document is touched).
  Usage: powershell -File word_finalise.ps1 -Docx <path> [-Pdf <path>]
#>
param([Parameter(Mandatory)][string]$Docx, [string]$Pdf = "")
$ErrorActionPreference = "Stop"
if (Get-Process WINWORD -ErrorAction SilentlyContinue) { throw "Word is already running; close it first so this script does not touch open documents." }
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open((Resolve-Path $Docx).Path)
    foreach ($t in $doc.TablesOfContents) { $t.Update() }
    $doc.Fields.Update() | Out-Null
    foreach ($t in $doc.TablesOfContents) { $t.Update() }
    $doc.Save()
    if ($Pdf) { $doc.ExportAsFixedFormat($Pdf, 17, $false, 0, 0, 0, 0, 0, $true, $true, 1) }  # 17 = PDF, bookmarks from headings
    $doc.Close()
} finally {
    $word.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
Write-Host "Finalised $Docx"
