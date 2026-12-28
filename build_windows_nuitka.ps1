param(
    [switch]$SkipTests,
    [switch]$FullTests,
    [string[]]$TestPaths = @(),
    [switch]$SkipDocumentation,
    [ValidateSet("x64", "x86")][string]$Architecture = "x64",
    [string]$PythonPath,
    [ValidatePattern('^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:b[1-9]\d*|-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$')]
    [string]$Version = "0.0.0-dev"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = $PSScriptRoot
$python = if ($PythonPath) { [System.IO.Path]::GetFullPath($PythonPath) } else { Join-Path $root ".venv\Scripts\python.exe" }
$originalTemp = $env:TEMP
$originalTmp = $env:TMP
$originalQtPlatform = $env:QT_QPA_PLATFORM
$originalQtFontDir = $env:QT_QPA_FONTDIR
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Virtual environment not found. Create .venv and install requirements-build.txt first."
}

Push-Location $root
try {
    $actualArchitecture = & $python -c "import struct; print('x64' if struct.calcsize('P') == 8 else 'x86')"
    if ($LASTEXITCODE -ne 0 -or $actualArchitecture -ne $Architecture) {
        throw "The selected Python runtime does not match $Architecture."
    }
    $pythonVersion = & $python -c "import platform; print(platform.python_version())"
    if (-not (Test-Path -LiteralPath "THIRD_PARTY_LICENSES\Python-$pythonVersion-LICENSE.txt" -PathType Leaf)) {
        throw "Python $pythonVersion does not match this profile's runtime notices. Select its interpreter with -PythonPath."
    }
    $env:BIMMERSTEIN_VERSION = $Version
    & $python -c "import nuitka, PyQt5, reportlab, usb.core, usb.backend.libusb1, usb1"
    if ($LASTEXITCODE -ne 0) {
        throw "Nuitka build dependencies are missing. Run: .venv\Scripts\python.exe -m pip install -r requirements-build.txt"
    }
    $usb1Dll = & $python -c "from pathlib import Path; import usb1; print(Path(usb1.__file__).with_name('libusb-1.0.dll'))"
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $usb1Dll -PathType Leaf)) {
        throw "The libusb1 Windows runtime DLL is missing."
    }

    if (-not $SkipDocumentation) {
        & $python "packaging\generate_icon.py"
        if ($LASTEXITCODE -ne 0) { throw "Application icon generation failed." }
        & $python "packaging\generate_version_info.py" --version $Version
        if ($LASTEXITCODE -ne 0) { throw "Windows version-metadata generation failed." }

        $env:QT_QPA_PLATFORM = "offscreen"
        $env:QT_QPA_FONTDIR = Join-Path $env:WINDIR "Fonts"
        & $python "packaging\capture_manual_screenshots.py"
        if ($LASTEXITCODE -ne 0) { throw "Manual screenshot generation failed." }
        & $python "packaging\build_user_manual.py"
        if ($LASTEXITCODE -ne 0) { throw "User-manual build failed." }
        foreach ($languageTag in @("es-MX", "fr-FR")) {
            & $python "packaging\capture_manual_screenshots.py" --language $languageTag
            if ($LASTEXITCODE -ne 0) { throw "Manual screenshots failed for $languageTag." }
            & $python "packaging\build_user_manual.py" --language $languageTag
            if ($LASTEXITCODE -ne 0) { throw "User manual build failed for $languageTag." }
        }
    }

    & $python -m engines.softbsl.verify_agent_artifacts
    if ($LASTEXITCODE -ne 0) { throw "RAM-agent artifact verification failed." }
    & $python -m engines.ms42_ms43.build --verify
    if ($LASTEXITCODE -ne 0) { throw "MS42/MS43 RAM-agent artifact verification failed." }
    & $python -m engines.ms42_ms43.build --verify --eeprom
    if ($LASTEXITCODE -ne 0) { throw "MS43 EEPROM-agent artifact verification failed." }
    & $python -m engines.ms42_ms43.build_hw_bsl_v1 --verify
    if ($LASTEXITCODE -ne 0) { throw "MS42/MS43 hardware-BSL artifact verification failed." }

    if (-not $SkipTests) {
        $checkArguments = @("packaging\check_offline.py")
        if ($FullTests) { $checkArguments += "--full" }
        $checkArguments += $TestPaths
        & $python @checkArguments
        if ($LASTEXITCODE -ne 0) { throw "Automated tests failed." }
    }

    $appDir = Join-Path $root "dist\$Architecture\BimmerStein ECU Tool"
    $buildDir = Join-Path $root "build\nuitka-$Architecture"
    foreach ($target in @($appDir, $buildDir)) {
        $fullTarget = [System.IO.Path]::GetFullPath($target)
        if (-not $fullTarget.StartsWith(($root.TrimEnd('\') + '\'), [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to clean a build path outside the repository: $fullTarget"
        }
        if (Test-Path -LiteralPath $fullTarget) {
            Remove-Item -LiteralPath $fullTarget -Recurse -Force
        }
    }

    New-Item -ItemType Directory -Path (Split-Path -Parent $appDir) -Force | Out-Null
    $outputDir = Join-Path $buildDir "output"
    $cacheDir = Join-Path $root ".tmp\nuitka-cache"
    $tempDir = Join-Path $buildDir "temp"
    New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
    New-Item -ItemType Directory -Path $cacheDir -Force | Out-Null
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    $env:NUITKA_CACHE_DIR = $cacheDir
    $env:TEMP = $tempDir
    $env:TMP = $tempDir

    $match = [regex]::Match($Version, '^(?<major>\d+)\.(?<minor>\d+)\.(?<patch>\d+)(?<beta>b\d+)?')
    if (-not $match.Success) { throw "Could not derive Nuitka version from: $Version" }
    $betaNumber = if ($match.Groups["beta"].Success) {
        [int]$match.Groups["beta"].Value.Substring(1)
    } else { 0 }
    $numericVersion = "$($match.Groups['major'].Value).$($match.Groups['minor'].Value).$($match.Groups['patch'].Value).$betaNumber"

    $qtTranslations = & $python -c "from PyQt5.QtCore import QLibraryInfo; print(QLibraryInfo.location(QLibraryInfo.TranslationsPath))"
    $nuitkaArguments = @(
        "-m", "nuitka",
        "--mode=standalone",
        "--msvc=latest",
        "--jobs=8",
        "--assume-yes-for-downloads",
        "--enable-plugin=pyqt5",
        "--include-module=serial.tools.list_ports_windows",
        "--windows-console-mode=disable",
        "--include-windows-runtime-dlls=yes",
        "--include-data-dir=$root\assets=assets",
        "--include-data-file=$qtTranslations\qtbase_es.qm=assets/i18n/qt/qtbase_es.qm",
        "--include-data-file=$qtTranslations\qtbase_fr.qm=assets/i18n/qt/qtbase_fr.qm",
        "--include-data-files=$root\data\ms42_ms43\*.json=data/ms42_ms43/",
        "--include-data-dir=$root\engines\patcher\patches=engines/patcher/patches",
        "--include-data-dir=$root\THIRD_PARTY_LICENSES=THIRD_PARTY_LICENSES",
        "--include-data-files=$root\engines\softbsl\*.hex=engines/softbsl/",
        "--include-data-file=$root\engines\softbsl\stage1_manifest.json=engines/softbsl/stage1_manifest.json",
        "--include-data-file=$root\engines\softbsl\agent_manifest.json=engines/softbsl/agent_manifest.json",
        "--include-data-file=$root\engines\patcher\definitions\BimmerStein MS41 Patch Definitions.xml=BimmerStein MS41 Patch Definitions.xml",
        "--include-data-file=$root\logger_definitions\BimmerStein MS41 Logger Definitions.xml=logger_definitions/BimmerStein MS41 Logger Definitions.xml",
        "--windows-icon-from-ico=$root\assets\bimmerstein_ecu_tool.ico",
        "--output-filename=BimmerStein ECU Tool.exe",
        "--output-dir=$outputDir",
        "--report=$buildDir\nuitka-report.xml",
        "--company-name=CAATZ",
        "--product-name=BimmerStein ECU Tool",
        "--file-description=BimmerStein ECU Tool",
        "--file-version=$numericVersion",
        "--product-version=$numericVersion",
        "--copyright=Copyright (C) 2026 CAATZ",
        "$root\packaging\nuitka_entry.py"
    )
    & $python @nuitkaArguments
    if ($LASTEXITCODE -ne 0) { throw "Nuitka build failed." }

    $builtApp = Join-Path $outputDir "nuitka_entry.dist"
    if (-not (Test-Path -LiteralPath (Join-Path $builtApp "BimmerStein ECU Tool.exe") -PathType Leaf)) {
        throw "Nuitka did not produce the expected standalone application."
    }
    $usb1Target = Join-Path $builtApp "usb1"
    New-Item -ItemType Directory -Path $usb1Target -Force | Out-Null
    Copy-Item -LiteralPath $usb1Dll -Destination $usb1Target
    if ($nuitkaArguments -contains "--msvc=latest") {
        & $python "packaging\stage_msvc_runtime.py" $builtApp
        if ($LASTEXITCODE -ne 0) { throw "Public MSVC runtime staging failed." }
    }
    Move-Item -LiteralPath $builtApp -Destination $appDir

    $releaseReadme = Get-Content -Raw -LiteralPath "README.md" -Encoding utf8
    $releaseReadme = $releaseReadme.Replace(
        'href="manual/USER_MANUAL.md"',
        'href="BimmerStein-ECU-Tool-User-Manual.pdf"'
    )
    $releaseReadme = $releaseReadme.Replace(
        'href="BUILDING.md">Build Guide</a>',
        'href="LICENSE.txt">License</a>'
    )
    foreach ($sourceOnlyLink in @(
        "User manual (web-readable Markdown)",
        "Build and release instructions",
        "Build instructions"
    )) {
        $releaseReadme = [regex]::Replace(
            $releaseReadme,
            "(?m)^- \[$([regex]::Escape($sourceOnlyLink))\]\([^)]+\)\r?\n?",
            ''
        )
    }
    $releaseReadme = $releaseReadme.Replace(
        '(output/pdf/BimmerStein-ECU-Tool-User-Manual.pdf)',
        '(BimmerStein-ECU-Tool-User-Manual.pdf)'
    )
    foreach ($sourceOnlyHeading in @("Run from source", "Verify and build", "Project layout")) {
        $releaseReadme = [regex]::Replace(
            $releaseReadme,
            "(?ms)^## $([regex]::Escape($sourceOnlyHeading))\r?\n.*?(?=^## |\z)",
            ''
        )
    }
    $releaseReadme = $releaseReadme.Replace('(LICENSE)', '(LICENSE.txt)')
    foreach ($languageTag in @("es-MX", "fr-FR")) {
        $releaseReadme = $releaseReadme.Replace("docs/$languageTag/README.md", "languages/$languageTag/README.md")
    }
    $releaseReadme = $releaseReadme.Replace('(manual/USER_MANUAL.md)', '(BimmerStein-ECU-Tool-User-Manual.pdf)')
    $releaseReadme = $releaseReadme.Replace('(docs/MS42_MS43.md', '(MS42_MS43.md')
    $releaseReadme = $releaseReadme.Replace('(docs/MS41_EEPROM.md)', '(MS41_EEPROM.md)')
    $releaseReadme = $releaseReadme.Replace('(docs/MS41_LIMITERS.md)', '(MS41_LIMITERS.md)')
    [System.IO.File]::WriteAllText(
        (Join-Path $appDir "README.md"),
        $releaseReadme,
        [System.Text.UTF8Encoding]::new($false)
    )
    Copy-Item -LiteralPath "LICENSE" -Destination (Join-Path $appDir "LICENSE.txt")
    $releaseNotes = (Get-Content -Raw -LiteralPath "RELEASE_NOTES.md" -Encoding utf8).Replace('(docs/MS42_MS43.md)', '(MS42_MS43.md)')
    [System.IO.File]::WriteAllText((Join-Path $appDir "RELEASE_NOTES.md"), $releaseNotes, [System.Text.UTF8Encoding]::new($false))
    Copy-Item -LiteralPath "THIRD_PARTY_NOTICES.md" -Destination $appDir
    $familyGuide = Get-Content -Raw -LiteralPath "docs\MS42_MS43.md" -Encoding utf8
    [System.IO.File]::WriteAllText((Join-Path $appDir "MS42_MS43.md"), $familyGuide, [System.Text.UTF8Encoding]::new($false))
    Copy-Item -LiteralPath "docs\MS41_EEPROM.md" -Destination $appDir
    Copy-Item -LiteralPath "docs\MS41_LIMITERS.md" -Destination $appDir
    Copy-Item -LiteralPath "output\pdf\BimmerStein-ECU-Tool-User-Manual.pdf" -Destination $appDir
    foreach ($languageTag in @("es-MX", "fr-FR")) {
        $languageDir = Join-Path $appDir "languages\$languageTag"
        New-Item -ItemType Directory -Path $languageDir -Force | Out-Null
        foreach ($document in @("MS41_EEPROM.md", "MS41_LIMITERS.md", "MS42_MS43.md", "README.md", "RELEASE_NOTES.md", "THIRD_PARTY_NOTICES.md")) {
            $localized = Get-Content -Raw -LiteralPath "docs\$languageTag\$document" -Encoding utf8
            $manualName = "BimmerStein-ECU-Tool-User-Manual-$languageTag.pdf"
            $localized = $localized.Replace("../../manual/$languageTag/USER_MANUAL.md", $manualName)
            $localized = $localized.Replace("../../output/pdf/$manualName", $manualName)
            $localized = $localized.Replace('](../../LICENSE)', '](../../LICENSE.txt)')
            [System.IO.File]::WriteAllText((Join-Path $languageDir $document), $localized, [System.Text.UTF8Encoding]::new($false))
        }
        Copy-Item -LiteralPath "output\pdf\BimmerStein-ECU-Tool-User-Manual-$languageTag.pdf" -Destination $languageDir
    }

    $verificationLines = & $python "packaging\verify_dist.py" --backend nuitka --expected-version $Version --architecture $Architecture $appDir
    if ($LASTEXITCODE -ne 0) { throw "Nuitka packaged-runtime verification failed." }
    $verification = ($verificationLines -join [Environment]::NewLine) | ConvertFrom-Json
    $buildInfo = [ordered]@{
        version = $Version
        platform = "Windows $Architecture"
        build_backend = "nuitka"
        calibration_definitions_bundled = $true
        vc_runtime_deployment = "application-local"
        vc_runtime_files_unmodified = $true
        vc_runtime_files = $verification.msvc_runtime
    }
    $buildInfo | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $appDir "RELEASE-METADATA.json") -Encoding utf8
    $verificationLines | Write-Output

    Write-Host "Nuitka package ready: dist\$Architecture\BimmerStein ECU Tool"
}
finally {
    Remove-Item Env:BIMMERSTEIN_VERSION -ErrorAction SilentlyContinue
    Remove-Item Env:NUITKA_CACHE_DIR -ErrorAction SilentlyContinue
    $env:TEMP = $originalTemp
    $env:TMP = $originalTmp
    $env:QT_QPA_PLATFORM = $originalQtPlatform
    $env:QT_QPA_FONTDIR = $originalQtFontDir
    Pop-Location
}
