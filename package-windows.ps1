param(
    [Parameter(Mandatory)][string]$OutputDirectory,
    [string]$Python = 'python',
    [string]$RawAccelDirectory
)
$ErrorActionPreference = 'Stop'
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
$rawAccel = if ($RawAccelDirectory) { (Resolve-Path -LiteralPath $RawAccelDirectory).Path }
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Test-Path "$out\dist\HugaMouse") { throw 'Choose a fresh output directory' }
    [void](New-Item -ItemType Directory -Path $out -Force)
    $compiler = "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe"
    & $compiler /nologo /platform:x86 /optimize+ "/out:$out\Camera.exe" Camera.cs
    if ($LASTEXITCODE) { throw 'Bridge build failed' }
    $manifest = Join-Path $out '_huga_version.json'
    & $Python -B -c 'import sys, updates; updates.write_manifest(sys.argv[1])' $manifest
    if ($LASTEXITCODE) { throw 'Version manifest generation failed' }

    $bundle = @(
        '--onedir', '--windowed', '--noupx', '--uac-uiaccess',
        '--name', 'HugaMouse', '--icon', "$PSScriptRoot\hugamus.ico",
        '--add-data', "$PSScriptRoot\controls.zip:.",
        '--add-data', "$PSScriptRoot\hugamus.ico:.",
        '--add-data', "${manifest}:.",
        '--add-binary', "$out\Camera.exe:.",
        '--collect-all', 'libusb_package', '--hidden-import', 'usb.backend.libusb1',
        '--specpath', "$out\spec", '--distpath', "$out\dist", '--workpath', "$out\work",
        '--paths', $PSScriptRoot
    )
    if ($rawAccel) {
        $backend = Join-Path $out 'Nano movement'
        [void](New-Item -ItemType Directory -Force -Path $backend)
        $compiler64 = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
        & $compiler64 /nologo /platform:x64 /optimize+ /reference:Microsoft.CSharp.dll `
            "/out:$backend\NanoMotion.exe" "/reference:$rawAccel\wrapper.dll" `
            "/reference:$rawAccel\Newtonsoft.Json.dll" NanoMotion.cs
        if ($LASTEXITCODE) { throw 'Nano movement compilation failed' }
        foreach ($file in 'wrapper.dll', 'Newtonsoft.Json.dll', 'LICENSE') {
            $bundle += @('--add-data', "$rawAccel\${file}:Nano movement")
        }
        $bundle += @('--add-data', "$backend\NanoMotion.exe:Nano movement")
    }
    & $Python -B -m unittest
    if ($LASTEXITCODE) { throw 'Tests failed' }
    & $Python -m PyInstaller @bundle (Join-Path $PSScriptRoot 'windows_app.py')
    if ($LASTEXITCODE) { throw 'Packaging failed' }
    Write-Output 'Unsigned UIAccess build. Sign and install the entire directory in a protected location before use.'
} finally { Pop-Location }
