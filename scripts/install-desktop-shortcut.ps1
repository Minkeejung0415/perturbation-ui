param(
    [string]$Destination = [Environment]::GetFolderPath('Desktop'),
    [string]$Distro = 'Ubuntu-24.04'
)
$ErrorActionPreference = 'Stop'

$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$drive = $repo.Substring(0, 1).ToLower()
$wslRepo = '/mnt/' + $drive + $repo.Substring(2).Replace('\', '/')

$wslg = 'C:\Program Files\WSL\wslg.exe'
$wsl = 'C:\Windows\System32\wsl.exe'
if (Test-Path $wslg) { $target = $wslg; $style = 1 } else { $target = $wsl; $style = 7 }

$lnkPath = Join-Path $Destination 'ExpMaster (RISER).lnk'
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($lnkPath)
$lnk.TargetPath = $target
$lnk.Arguments = "-d $Distro --cd ~ -- bash $wslRepo/scripts/expmaster-launch.sh"
$lnk.WindowStyle = $style
$lnk.Description = 'ExpMaster perturbation platform (RISER)'
$lnk.Save()
Write-Output $lnkPath
