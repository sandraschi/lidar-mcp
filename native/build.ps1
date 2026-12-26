$ErrorActionPreference = "Stop"
$env:Path = "$env:USERPROFILE\.bun\bin;$env:USERPROFILE\.cargo\bin;$env:Path"
$Root = Split-Path -Parent $PSScriptRoot
$RepoName = Split-Path -Leaf $Root
$Triple = "x86_64-pc-windows-msvc"
$ResourceDir = "$PSScriptRoot\resources"
$DevDir = "$PSScriptRoot\binaries"
New-Item -ItemType Directory -Force -Path $ResourceDir, $DevDir | Out-Null

# Single source for the installed app's port and version: what the Rust shell and Tauri use.
$portMatch = [regex]::Match((Get-Content "$PSScriptRoot\src\backend.rs" -Raw), 'const BACKEND_PORT: u16 = (\d+);')
if (-not $portMatch.Success) { throw "BACKEND_PORT not found in native/src/backend.rs" }
$BackendPort = $portMatch.Groups[1].Value
$Version = (Get-Content "$PSScriptRoot\tauri.conf.json" -Raw | ConvertFrom-Json).version

Write-Host "=== ${RepoName} $Version Tauri Release Build (backend port $BackendPort) ===" -ForegroundColor Cyan

# Step 1: TypeScript lint gate + frontend build
$frontendDirs = @("web_sota", "webapp/frontend", "webapp")
foreach ($dir in $frontendDirs) {
    $frontend = Join-Path $Root $dir
    if (Test-Path "$frontend\package.json") {
        Write-Host "-> [1/4] Building frontend ($dir)..." -ForegroundColor Yellow
        Push-Location $frontend
        bun install 2>$null

        Write-Host "  tsc --noEmit..." -ForegroundColor Gray
        $tscOut = bunx tsc --noEmit 2>&1
        $tscExit = $LASTEXITCODE
        if ($tscExit -ne 0) {
            Write-Host "  TypeScript compilation FAILED - fix errors before building NSIS" -ForegroundColor Red
            Write-Host $tscOut
            throw "TypeScript compilation failed - fix all errors before building NSIS installer"
        }

        # The installed app talks to its own backend port, never the dev backend.
        $env:VITE_API_BASE = "http://127.0.0.1:$BackendPort"
        bun run build
        $buildExit = $LASTEXITCODE
        Remove-Item Env:\VITE_API_BASE -ErrorAction SilentlyContinue
        if ($buildExit -ne 0) { throw "Frontend build failed" }
        if (-not (Select-String -Path "$frontend\dist\assets\*.js" -SimpleMatch "127.0.0.1:$BackendPort" -Quiet)) {
            throw "Frontend bundle does not contain the installed app's port $BackendPort"
        }
        Pop-Location
        break
    }
}

# Step 2: PyInstaller backend (onefile)
Write-Host "-> [2/4] PyInstaller backend..." -ForegroundColor Yellow
$specFile = "$Root\${RepoName}-backend.spec"
if (Test-Path $specFile) {
    Push-Location $Root
    # Patch fastmcp to not crash on missing metadata (dist-info stripped below)
    $fm = "$Root\.venv\Lib\site-packages\fastmcp\__init__.py"
    if (Test-Path $fm) {
        $c = Get-Content $fm -Raw
        if ($c -match 'except PackageNotFoundError:\s+    __version__ = _version\("fastmcp"\)') {
            $c = $c -replace 'except PackageNotFoundError:\s+    __version__ = _version\("fastmcp"\)', 'except PackageNotFoundError:
    try:
        __version__ = _version("fastmcp")
    except PackageNotFoundError:
        __version__ = "0.0.0"'
            Set-Content $fm -Value $c -Encoding utf8
            Write-Host "  Patched fastmcp metadata fallback" -ForegroundColor Yellow
        }
    }
    # PyInstaller MUST run from the project venv, not `uv run pyinstaller` --
    # that resolves to the isolated global uv-tool environment (no project
    # packages visible there), so copy_metadata("fastmcp") in the spec file
    # silently fails and the frozen exe crashes with PackageNotFoundError at
    # import time. See TAURI_PRODUCTION_PITFALLS.md sec 13 #12-13.
    $pyiExe = "$Root\.venv\Scripts\pyinstaller.exe"
    if (-not (Test-Path $pyiExe)) {
        Write-Host "  pyinstaller missing from project venv - adding as dev dependency" -ForegroundColor Yellow
        Push-Location $Root
        uv add --dev pyinstaller pefile altgraph
        uv sync
        Pop-Location
    }
    Remove-Item "$Root\dist\${RepoName}-backend.exe" -Force -ErrorAction SilentlyContinue
    & $pyiExe "$specFile" --clean --noconfirm
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
    Pop-Location
} else {
    Write-Host "  WARNING: spec file not found at $specFile - using existing backend exe if present" -ForegroundColor DarkYellow
}

# Step 3: Embed in Tauri resources (+ dev fallback)
Write-Host "-> [3/4] Embedding backend..." -ForegroundColor Yellow
$src = "$Root\dist\${RepoName}-backend.exe"
if (-not (Test-Path $src)) { throw "Backend exe not found at $src - PyInstaller step failed" }
$sizeMB = [math]::Round((Get-Item $src).Length / 1MB, 1)
if ($sizeMB -lt 5) { throw "Backend exe is only $sizeMB MB - PyInstaller produced an empty/broken binary" }

Write-Host "  Smoke-testing frozen binary (HTTP)..." -ForegroundColor Yellow
# Free ephemeral port and real answers: "still alive after 5 s" proved nothing.
$probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$probe.Start(); $testPort = $probe.LocalEndpoint.Port; $probe.Stop()
$crashLog = "$Root\dist\pyi-crash.log"
$smokeEnv = @{ PORT = "$testPort"; HOST = "127.0.0.1"; LIDAR_MCP_TAURI = "1"; MCP_TRANSPORT = $null; MCP_PORT = $null }
$oldEnv = @{}
foreach ($k in $smokeEnv.Keys) {
    $oldEnv[$k] = [Environment]::GetEnvironmentVariable($k)
    [Environment]::SetEnvironmentVariable($k, $smokeEnv[$k])
}
$testProc = Start-Process -FilePath $src -NoNewWindow -PassThru -RedirectStandardError $crashLog -RedirectStandardOutput "$crashLog.out"
foreach ($k in $oldEnv.Keys) { [Environment]::SetEnvironmentVariable($k, $oldEnv[$k]) }
$failure = "no HTTP 200 from /api/health on port $testPort"
try {
    for ($i = 0; $i -lt 90 -and -not $testProc.HasExited; $i++) {
        Start-Sleep -Seconds 1
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:$testPort/api/health" -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -ne 200) { continue }
        } catch { continue }
        $tools = Invoke-RestMethod "http://127.0.0.1:$testPort/api/tools" -TimeoutSec 15
        if (@($tools.data.tools).Count -lt 1) { $failure = "/api/tools lists no tools" } else { $failure = $null }
        break
    }
} finally {
    if (-not $testProc.HasExited) { cmd.exe /c "taskkill /F /T /PID $($testProc.Id) >nul 2>&1" }  # /T: the onefile child too
}
if ($failure) { throw "Frozen binary smoke failed: ${failure}`n$(Get-Content $crashLog -Raw -ErrorAction SilentlyContinue)" }
Remove-Item $crashLog, "$crashLog.out" -Force -ErrorAction SilentlyContinue
Write-Host "  HTTP smoke PASSED (health and /api/tools on port $testPort)" -ForegroundColor Green

Write-Host "  Smoke-testing frozen binary (stdio MCP handshake)..." -ForegroundColor Yellow
& "$Root\.venv\Scripts\python.exe" "$Root\scripts\smoke_stdio.py" $src --stdio
if ($LASTEXITCODE -ne 0) { throw "Frozen binary failed the stdio MCP handshake" }

Copy-Item $src "$ResourceDir\${RepoName}-backend.exe" -Force
Copy-Item $src "$DevDir\${RepoName}-backend-$Triple.exe" -Force
Write-Host "  Backend exe: $((Get-Item $src).Length / 1MB) MB" -ForegroundColor Green

# Step 4: Single NSIS installer
Write-Host "-> [4/4] Tauri NSIS bundle..." -ForegroundColor Yellow
Push-Location $PSScriptRoot
$env:Path = "$env:USERPROFILE\.cargo\bin;$env:Path"
npx @tauri-apps/cli build --bundles nsis
if ($LASTEXITCODE -ne 0) { throw "Tauri build failed with exit code $LASTEXITCODE" }
Pop-Location

# Stage to repo dist/
$distDir = Join-Path $Root "dist"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$nsisDir = "$PSScriptRoot\target\release\bundle\nsis"
$installer = "$nsisDir\lidar-mcp_${Version}_x64-setup.exe"
if (-not (Test-Path $installer)) { throw "Installer not found at $installer" }
Copy-Item $installer "$distDir\${RepoName}-${Version}-setup.exe" -Force
Remove-Item -Force "$PSScriptRoot\target\release\${RepoName}-backend.exe" -ErrorAction SilentlyContinue

Write-Host "=== Build complete ===" -ForegroundColor Green
Write-Host "Ship: $distDir\${RepoName}-${Version}-setup.exe"
