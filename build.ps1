param([switch]$CheckSmartNav)
$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $compiler = "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe"
    & $compiler /nologo /platform:x86 /optimize+ /out:Camera.exe Camera.cs
    if ($LASTEXITCODE) { throw "Camera compilation failed" }
    & $compiler /nologo /platform:anycpu /optimize+ /target:winexe /reference:System.Windows.Forms.dll /win32icon:hugamus.ico /out:HugaMouse.exe Launcher.cs
    if ($LASTEXITCODE) { throw "Launcher compilation failed" }
    if ($CheckSmartNav) {
        & .\Camera.exe --check
        if ($LASTEXITCODE) { throw "Optional SmartNAV camera library check failed" }
    }
    python -B -m unittest
    if ($LASTEXITCODE) { throw "Tests failed" }
} finally { Pop-Location }
