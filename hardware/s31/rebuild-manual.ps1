# Run from PowerShell with KiCad 10.0.x and a Windows Python containing reportlab and pymupdf.
param([string]$Cli = "kicad-cli", [string]$Python = "python")
$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = '1'
$dir = Join-Path $PSScriptRoot "manual-build"
[void](New-Item -ItemType Directory -Path $dir -Force)
$pcb = Join-Path $PSScriptRoot "s31.kicad_pcb"
$sch = Join-Path $PSScriptRoot "s31.kicad_sch"
function Invoke-S31KiCad {
    & $Cli @args
    if ($LASTEXITCODE -ne 0) { throw "KiCad export failed ($LASTEXITCODE) for $args" }
}
Invoke-S31KiCad pcb render --side top --quality high --width 1800 --height 1960 --zoom 0.735 -o "$dir/front.png" $pcb
Invoke-S31KiCad pcb render --side bottom --quality high --width 1800 --height 1960 --zoom 0.735 -o "$dir/back.png" $pcb
Invoke-S31KiCad pcb export pdf --mode-single --check-zones --no-property-popups --layers "F.Cu,F.Silkscreen,Edge.Cuts" -o "$dir/Ptop.pdf" $pcb
Invoke-S31KiCad pcb export pdf --mode-single --mirror --check-zones --no-property-popups --layers "B.Cu,B.Silkscreen,Edge.Cuts" -o "$dir/Pbottom.pdf" $pcb
Invoke-S31KiCad sch export pdf -o "$dir/sch.pdf" $sch
Invoke-S31KiCad sch export pdf -o "$dir/hx28005.pdf" "$PSScriptRoot/validation/hx28005/hx28005.kicad_sch"
& $Python "$PSScriptRoot/manual.py" $dir "$dir/S31-A0-WIP.pdf"
if ($LASTEXITCODE -ne 0) { throw "Manual generation failed" }
Write-Output "$dir/S31-A0-WIP.pdf"
