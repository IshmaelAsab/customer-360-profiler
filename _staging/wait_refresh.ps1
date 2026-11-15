<#
  Waits until no Refresh command is running on the local Power BI Desktop engine (or until -TimeoutSec),
  then prints elapsed time. Used when a long table refresh outlives the modelling tool's request timeout.
  Usage: powershell -File wait_refresh.ps1 -Port 62499 [-TimeoutSec 1800]
#>
param([int]$Port = 62499, [int]$TimeoutSec = 1800)
$dll = Get-ChildItem (Split-Path (Get-Process PBIDesktop).Path) -Filter "Microsoft.PowerBI.AdomdClient.dll" | Select-Object -First 1
Add-Type -Path $dll.FullName
$start = Get-Date
while ($true) {
    $conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$Port")
    $conn.Open()
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = "SELECT COMMAND_ELAPSED_TIME_MS, COMMAND_TEXT FROM `$SYSTEM.DISCOVER_COMMANDS"
    $r = $cmd.ExecuteReader(); $running = 0
    while ($r.Read()) { if ("$($r.GetValue(1))" -match "<Refresh" -and [int64]$r.GetValue(0) -gt 0) { $running++ } }
    $r.Close(); $conn.Close()
    $elapsed = [int]((Get-Date) - $start).TotalSeconds
    if ($running -eq 0) { Write-Host "No refresh running (waited $elapsed s)"; break }
    if ($elapsed -ge $TimeoutSec) { Write-Host "Timeout after $elapsed s; refresh still running"; exit 1 }
    Start-Sleep -Seconds 5
}
