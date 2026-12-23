# Installs the fresh installer without questions, then checks the shortcut, its logo, the installed program and
# the uninstaller. Used by the "Build Windows Studio" workflow. It leaves nothing behind.
$ErrorActionPreference = "Stop"
$setup = (Get-ChildItem dist\*-Setup.exe | Select-Object -First 1).FullName
$pictures = New-Item -ItemType Directory -Force dist\pictures
Add-Type -AssemblyName System.Drawing, System.Windows.Forms

function Save-Screen($name) {
  try {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save("$pictures\$name.png")
  } catch { Write-Host "no picture ${name}: $_" }
}
function Save-Icon($file, $name) {
  $icon = [System.Drawing.Icon]::ExtractAssociatedIcon($file)
  $icon.ToBitmap().Save("$pictures\$name.png")
}

# The windows a person sees
$w = Start-Process $setup -ArgumentList "/CURRENTUSER" -PassThru
Start-Sleep 8
Save-Screen "1_installer"
Get-Process | Where-Object { $_.ProcessName -like "LithoLog-Studio*" } | Stop-Process -Force -ErrorAction SilentlyContinue

Write-Host "Installing ..."
$log = Join-Path $PWD "dist\install.log"
$p = Start-Process $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/LOG=`"$log`"" -PassThru -Wait
if ($p.ExitCode -ne 0) { Get-Content $log -Tail 40; throw "Installer ended with $($p.ExitCode)" }

$app = Join-Path $env:LOCALAPPDATA "Programs\LithoLog Studio"
$exe = Join-Path $app "LithoLogStudio.exe"
if (-not (Test-Path $exe)) { throw "The program is not in $app" }
Write-Host "PASS: installed in $app"

$shell = New-Object -ComObject WScript.Shell
$places = @{ desktop = [Environment]::GetFolderPath("Desktop"); start = [Environment]::GetFolderPath("Programs") }
foreach ($k in $places.Keys) {
  $lnk = Join-Path $places[$k] "LithoLog Studio.lnk"
  if (-not (Test-Path $lnk)) { throw "No shortcut: $lnk" }
  $s = $shell.CreateShortcut($lnk)
  if ($s.TargetPath -ne $exe) { throw "The $k shortcut starts $($s.TargetPath)" }
  if ($s.IconLocation -notlike "*litholog.ico*") { throw "The $k shortcut has the picture $($s.IconLocation)" }
  Write-Host "PASS: $k shortcut, picture $($s.IconLocation)"
}
Save-Icon $exe "program_logo"
Save-Icon $setup "installer_logo"
# The program must carry the LithoLog logo, not the one that PyInstaller gives by default
$got = [System.Drawing.Icon]::ExtractAssociatedIcon($exe).ToBitmap()
$want = (New-Object System.Drawing.Icon "packaging\litholog.ico", 32, 32).ToBitmap()
$differ = 0
for ($x = 0; $x -lt 32; $x++) { for ($y = 0; $y -lt 32; $y++) {
  $a = $got.GetPixel($x, $y); $b = $want.GetPixel($x, $y)
  if ([Math]::Abs($a.R - $b.R) + [Math]::Abs($a.G - $b.G) + [Math]::Abs($a.B - $b.B) -gt 60 -and $b.A -gt 200) { $differ++ }
} }
if ($differ -gt 40) { throw "The program does not show the LithoLog logo ($differ of 1024 points differ)" }
$v = (Get-Item $exe).VersionInfo
Write-Host "PASS: LithoLog logo on the program, $($v.ProductName) $($v.ProductVersion)"

Write-Host "Self-check of the installed program ..."
$report = Join-Path $PWD "dist\self_check_installed.txt"
$p = Start-Process $exe -ArgumentList "--self-check", "`"$report`"" -PassThru
if (-not $p.WaitForExit(420000)) { $p.Kill(); throw "The self-check did not end" }
Get-Content $report
if (-not (Select-String -Path $report -Pattern "RESULT: PASS" -Quiet)) { throw "Self-check of the installed program failed" }

try { (New-Object -ComObject Shell.Application).MinimizeAll(); Start-Sleep 3 } catch {}
Save-Screen "2_desktop"
$run = $shell.Run("`"$(Join-Path $places.desktop 'LithoLog Studio.lnk')`"")
Start-Sleep 45
Save-Screen "3_program"
$open = Get-Process LithoLogStudio -ErrorAction SilentlyContinue
if (-not $open) { throw "The desktop shortcut did not start the program" }
Write-Host "PASS: the desktop shortcut starts the program"
$open | Stop-Process -Force
Start-Sleep 3

Write-Host "Removing ..."
$p = Start-Process (Join-Path $app "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru -Wait
Start-Sleep 8
foreach ($k in $places.Keys) { if (Test-Path (Join-Path $places[$k] "LithoLog Studio.lnk")) { throw "The $k shortcut stayed" } }
if (Test-Path $exe) { throw "The program stayed after removal" }
Write-Host "PASS: removed cleanly"
