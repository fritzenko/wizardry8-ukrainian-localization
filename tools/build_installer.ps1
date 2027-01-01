$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$GameDir = Split-Path -Parent $Root
$ReleaseDir = Join-Path $Root "release"
$InstDir = Join-Path $Root "installer"
$DocsDir = Join-Path $Root "docs"
$Csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

Write-Host "=== 1/5 Building fonts, UI graphics & Patches\PATCH.002 ==="
python (Join-Path $Root "tools\sti_font.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python (Join-Path $Root "tools\ui_gfx.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python (Join-Path $Root "tools\build_patch.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python (Join-Path $Root "tools\verify_all.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n=== 2/5 Building compact Ukrainian payload & icon ==="
python (Join-Path $Root "tools\build_installer_payload.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n=== 3/5 Compiling Wizardry8_UK_Installer_v1.1.exe ==="
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
$OutExe = Join-Path $ReleaseDir "Wizardry8_UK_Installer_v1.1.exe"
& $Csc /nologo /target:winexe /platform:anycpu /optimize+ `
    "/win32icon:$InstDir\wiz8_uk.ico" `
    "/resource:$InstDir\uk_patch_payload.dat,uk_patch_payload.dat" `
    /reference:System.Windows.Forms.dll `
    /reference:System.Drawing.dll `
    "/out:$OutExe" `
    "$InstDir\Wiz8UkInstaller.cs"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n=== 4/5 Packaging ZIP archive & SHA-256 checksums ==="
Copy-Item -Force (Join-Path $DocsDir "README_UK.txt") (Join-Path $ReleaseDir "README_UK.txt")
$OutZip = Join-Path $ReleaseDir "Wizardry8_UK_Installer_v1.1.zip"
if (Test-Path $OutZip) { Remove-Item $OutZip -Force }
Compress-Archive -Path $OutExe, (Join-Path $ReleaseDir "README_UK.txt") -DestinationPath $OutZip -CompressionLevel Optimal

$hExe = (Get-FileHash $OutExe -Algorithm SHA256).Hash
$hZip = (Get-FileHash $OutZip -Algorithm SHA256).Hash
$szExe = (Get-Item $OutExe).Length
$szZip = (Get-Item $OutZip).Length

$shaText = @"
SHA-256 контрольні суми (Wizardry 8 — Українізатор v1.1.0)
Wizardry8_UK_Installer_v1.1.exe ($szExe байт): $hExe
Wizardry8_UK_Installer_v1.1.zip ($szZip байт): $hZip
"@
Set-Content -Path (Join-Path $ReleaseDir "SHA256.txt") -Value $shaText -Encoding UTF8
Set-Content -Path (Join-Path $DocsDir "SHA256.txt") -Value $shaText -Encoding UTF8
Write-Host $shaText

Write-Host "`n=== 5/5 Done! Release artifacts ready in: $ReleaseDir ==="
