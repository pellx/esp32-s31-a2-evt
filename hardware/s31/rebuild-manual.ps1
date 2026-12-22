# Run from PowerShell with KiCad 10.0.x and a Windows Python containing reportlab and pymupdf.
param([string]$Cli = "kicad-cli", [string]$Python = "python", [switch]$Preview)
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
$module = Join-Path $PSScriptRoot "validation/hx28005/hx28005.kicad_sch"
Invoke-S31KiCad sch erc --severity-all --format json -o "$dir/board-erc.json" $sch
Invoke-S31KiCad sch erc --severity-all --format json -o "$dir/module-erc.json" $module
Invoke-S31KiCad pcb drc --all-track-errors --refill-zones --schematic-parity --severity-all --format json -o "$dir/board-drc.json" $pcb
Invoke-S31KiCad pcb render --side top --quality high --width 2000 --height 2000 --zoom 0.69 -o "$dir/front.png" $pcb
Invoke-S31KiCad pcb render --side bottom --quality high --width 2000 --height 2000 --zoom 0.69 -o "$dir/back.png" $pcb
Invoke-S31KiCad pcb export pdf --mode-single --check-zones --no-property-popups --layers "F.Cu,F.Silkscreen,Edge.Cuts" -o "$dir/Ptop.pdf" $pcb
Invoke-S31KiCad pcb export pdf --mode-single --mirror --check-zones --no-property-popups --layers "B.Cu,B.Silkscreen,Edge.Cuts" -o "$dir/Pbottom.pdf" $pcb
Invoke-S31KiCad sch export netlist --format kicadxml -o "$dir/s31.xml" $sch
Invoke-S31KiCad sch export pdf -o "$dir/sch.pdf" $sch
Invoke-S31KiCad sch export pdf -o "$dir/hx28005.pdf" "$PSScriptRoot/validation/hx28005/hx28005.kicad_sch"
$outputFile = Join-Path $dir "S31-A2-EVT.pdf"
$options = @()
if ($Preview) {
    $outputFile = Join-Path $dir "S31-A2-EVT-preview.pdf"
    $options = @("--preview")
}
& $Python "$PSScriptRoot/manual.py" $dir $outputFile @options
if ($LASTEXITCODE -ne 0) { throw "Manual generation failed" }
Write-Output $outputFile
