$projectRoot = Split-Path -Parent $PSScriptRoot
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 "/out:$projectRoot\Saber.exe" "/win32icon:$projectRoot\animations\saber.ico" /reference:System.Windows.Forms.dll "$PSScriptRoot\SaberLauncher.cs"
if ($LASTEXITCODE -ne 0) { throw 'Saber launcher build failed.' }
