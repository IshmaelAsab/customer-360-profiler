<#
  Native-resolution capture of a region of the Power BI Desktop monitor (for documentation screenshots).
  Usage: powershell -File grab_screen.ps1 -Out <png> [-Screen <index>] [-X0 <frac> -Y0 <frac> -X1 <frac> -Y1 <frac>]
  Fractions are of the chosen screen's width/height. -List prints the screens.
#>
param([string]$Out = "", [int]$Screen = -1, [double]$X0 = 0, [double]$Y0 = 0, [double]$X1 = 1, [double]$Y1 = 1, [switch]$List)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class Dpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }
"@
[Dpi]::SetProcessDPIAware() | Out-Null
$screens = [System.Windows.Forms.Screen]::AllScreens
if ($List) { $i = 0; foreach ($s in $screens) { "$i $($s.DeviceName) primary=$($s.Primary) $($s.Bounds)"; $i++ }; return }
if ($Screen -lt 0) { $Screen = [array]::IndexOf($screens, ($screens | Where-Object { -not $_.Primary } | Select-Object -First 1)); if ($Screen -lt 0) { $Screen = 0 } }
$b = $screens[$Screen].Bounds
$x = [int]($b.X + $X0 * $b.Width); $y = [int]($b.Y + $Y0 * $b.Height)
$w = [int](($X1 - $X0) * $b.Width); $h = [int](($Y1 - $Y0) * $b.Height)
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($x, $y, 0, 0, $bmp.Size)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
"saved $Out ($w x $h) from screen $Screen"
