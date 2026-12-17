param([switch]$CheckSmartNav, [string]$RawAccelDirectory)
$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $compiler = "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe"
    & $compiler /nologo /platform:x86 /optimize+ /out:Camera.exe Camera.cs
    if ($LASTEXITCODE) { throw "Camera compilation failed" }
    & $compiler /nologo /platform:anycpu /optimize+ /target:winexe /reference:System.Windows.Forms.dll /win32icon:hugamus.ico /out:HugaMouse.exe Launcher.cs
    if ($LASTEXITCODE) { throw "Launcher compilation failed" }
    if ($RawAccelDirectory) {
        $source = (Resolve-Path -LiteralPath $RawAccelDirectory).Path
        $backend = Join-Path $PSScriptRoot 'Nano movement'
        [void](New-Item -ItemType Directory -Force -Path $backend)
        foreach ($file in 'wrapper.dll', 'Newtonsoft.Json.dll', 'LICENSE') {
            $original = Join-Path $source $file
            $destination = Join-Path $backend $file
            if ($original -ne $destination) { Copy-Item -LiteralPath $original -Destination $destination }
        }
        $compiler64 = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
        & $compiler64 /nologo /platform:x64 /optimize+ /reference:Microsoft.CSharp.dll "/out:$backend\NanoMotion.exe" "/reference:$backend\wrapper.dll" "/reference:$backend\Newtonsoft.Json.dll" NanoMotion.cs
        if ($LASTEXITCODE) { throw "Nano movement compilation failed" }
    }
    if ($CheckSmartNav) {
        & .\Camera.exe --check
        if ($LASTEXITCODE) { throw "Optional SmartNAV camera library check failed" }
    }
    python -B -m unittest
    if ($LASTEXITCODE) { throw "Tests failed" }
} finally { Pop-Location }
