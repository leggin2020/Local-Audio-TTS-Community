<#
Local Audio TTS: checks this PC, installs what is missing inside this folder, and tests the app.

window.ps1 shows its progress. It also runs on its own, with the checklist as text:
    Install.bat --console [-Lang es] [-NoShortcut] [-NoLaunch]
app\update.py runs it with -UpdateFor, to make a second set of components while the app is open.

Everything stays in this folder: .tools (uv and Python), .venv (components) and models. Nothing
needs administrator rights and no other program is changed. Works with Windows PowerShell 5.1.
#>
param(
    [string]$Events = '',
    [ValidateSet('', 'es', 'en')][string]$Lang = '',
    [switch]$NoShortcut,
    [switch]$NoLaunch,
    [string]$UpdateFor = ''
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
$App = if ($UpdateFor) { $UpdateFor } else { $Root }
$Tools = Join-Path $App '.tools'
$Venv = Join-Path $App $(if ($UpdateFor) { '.update\venv' } else { '.venv' })
$Python = Join-Path $Venv 'Scripts\python.exe'
$Uv = Join-Path $Tools 'uv.exe'
$Log = if ($UpdateFor) { Join-Path $App '.update\components.log' } else { Join-Path $Tools 'install.log' }

# The official uv release, pinned: the download must match this checksum.
$UvVersion = '0.14.0'
$UvUrl = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip"
$UvSha256 = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'

$Quiet = [bool]$Events
if (-not $Lang) { $Lang = if ((Get-UICulture).Name -like 'es*') { 'es' } else { 'en' } }
$Texts = (Get-Content (Join-Path $PSScriptRoot 'strings.json') -Raw -Encoding UTF8 | ConvertFrom-Json).$Lang
$Utf8 = New-Object System.Text.UTF8Encoding $false
$script:Shown = 0

function Write-Event([string]$Json) {
    [IO.File]::AppendAllText($Events, $Json + "`n", $Utf8)
}

function Show-Event($Item) {
    if ($Item.step -eq 'all') { return }
    $text = $Texts.($Item.key)
    if ($text) { $text = $text -f @($Item.values + @('', '', '')) }
    $mark = @{ ok = '[ OK ]'; warn = '[ !! ]'; fail = '[FAIL]'; action = '[ >> ]' }[$Item.state]
    if (-not $mark) { return }
    $color = @{ ok = 'Green'; warn = 'Yellow'; fail = 'Red'; action = 'Cyan' }[$Item.state]
    Write-Host ' ' -NoNewline
    Write-Host $mark -ForegroundColor $color -NoNewline
    Write-Host (" {0,-30} {1}" -f $Texts.($Item.step), $text)
    if ($Item.state -eq 'action') {
        Write-Host "        $($Item.url)" -ForegroundColor Cyan
        if ($Item.code) { Write-Host "        $($Item.code)" -ForegroundColor White }
        if ($Item.url -like 'https://huggingface.co/*' -or $Item.url -like 'https://hf.co/*') { Start-Process $Item.url }
    }
}

function Send([string]$Step, [string]$State, [string]$Key = '', [object[]]$Values = @()) {
    $item = [ordered]@{ step = $Step; state = $State; key = $Key; values = @($Values | ForEach-Object { "$_" }) }
    Write-Event (ConvertTo-Json $item -Compress)
    if (-not $Quiet) { Show-Event ([pscustomobject]$item) }
}

function Stop-Step([string]$Step, [string]$Key, [object[]]$Values = @()) {
    Send $Step 'fail' $Key $Values
    exit 1
}

function Invoke-Logged([string]$Program, [string[]]$Arguments) {
    # Programs write progress to stderr, which 'Stop' would take for a failure.
    $ErrorActionPreference = 'Continue'
    & $Program @Arguments 2>&1 | ForEach-Object { [IO.File]::AppendAllText($Log, "$_`n", $Utf8) }
    return $LASTEXITCODE
}

function Test-Reachable([string]$Address) {
    try {
        $request = [Net.WebRequest]::Create($Address)
        $request.Method = 'HEAD'; $request.Timeout = 15000; $request.UserAgent = 'LocalAudioTTS-Installer'
        $request.Proxy.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials
        $request.GetResponse().Close()
        return $true
    } catch [Net.WebException] {
        return $null -ne $_.Exception.Response  # any answer means that the site is reachable
    } catch { return $false }
}

# This computer

function Test-Computer {
    Send 'windows' 'running' 'working'
    $system = Get-CimInstance Win32_OperatingSystem
    if (-not [Environment]::Is64BitOperatingSystem -or [version]$system.Version -lt [version]'10.0') {
        Stop-Step 'windows' 'windowsBad'
    }
    Send 'windows' 'ok' 'windowsOk' @($system.Caption -replace '^Microsoft ')

    Send 'cpu' 'running' 'working'
    Add-Type -Namespace LocalAudio -Name Cpu -MemberDefinition '[DllImport("kernel32.dll")] public static extern bool IsProcessorFeaturePresent(uint feature);'
    if (-not [LocalAudio.Cpu]::IsProcessorFeaturePresent(40)) { Stop-Step 'cpu' 'cpuBad' }  # 40 is AVX2
    $name = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name -replace '\((R|TM)\)|CPU|@.*'
    Send 'cpu' 'ok' 'cpuOk' @(($name -replace '\s+', ' ').Trim())

    Send 'memory' 'running' 'working'
    $memory = [math]::Round($system.TotalVisibleMemorySize / 1MB)
    if ($memory -ge 15) { Send 'memory' 'ok' 'memoryOk' @($memory) } else { Send 'memory' 'warn' 'memoryLow' @($memory) }

    Send 'disk' 'running' 'working'
    # Windows allows 260 characters, and Python's own files below this folder take up to 148.
    if ($Root.Length -gt 110) { Stop-Step 'disk' 'folderLong' }
    try {
        $probe = Join-Path $Root ('.write-test-' + [guid]::NewGuid().ToString('N'))
        [IO.File]::WriteAllText($probe, 'x'); [IO.File]::Delete($probe)
    } catch { Stop-Step 'disk' 'folderBad' }
    $installed = (Test-Path $Python) -and (Test-Path (Join-Path $Root 'models\SHA256SUMS'))
    try { $free = [math]::Round((New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Root))).AvailableFreeSpace / 1GB, 1) }
    catch { $free = $null }  # a network folder
    if ($null -ne $free -and $free -lt 1.5 -and -not $installed) { Stop-Step 'disk' 'diskBad' @($free) }
    Send 'disk' 'ok' 'diskOk' @($(if ($null -eq $free) { '?' } else { $free }))
}

# What the app needs

function Install-Uv {
    Send 'tools' 'running' 'working'
    if ((Test-Path $Uv) -and ((& $Uv --version) -like "uv $UvVersion*")) { return Send 'tools' 'ok' 'ready' }
    Send 'tools' 'running' 'downloading'
    $zip = Join-Path $Tools 'uv.zip'
    try { Invoke-WebRequest $UvUrl -OutFile $zip -UseBasicParsing } catch {
        [IO.File]::AppendAllText($Log, "$_`n", $Utf8)
        Stop-Step 'tools' 'noNetwork' @('github.com')
    }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $UvSha256) {
        Remove-Item $zip
        Stop-Step 'tools' 'badDownload'
    }
    $unpacked = Join-Path $Tools 'uv-unpacked'
    Expand-Archive $zip $unpacked -Force
    Copy-Item (Join-Path $unpacked 'uv.exe') $Uv -Force
    Remove-Item $zip, $unpacked -Recurse -Force
    Send 'tools' 'ok' 'installed'
}

function Test-Venv {
    if (-not (Test-Path $Python)) { return $false }
    # Also false when the folder was moved: an environment remembers where its Python was.
    $check = 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)'
    return (Invoke-Logged $Python @('-c', $check)) -eq 0
}

function Install-Python {
    Send 'python' 'running' 'working'
    if (Test-Venv) { return Send 'python' 'ok' 'ready' }
    Send 'python' 'running' $(if (Test-Path $Venv) { 'repairing' } else { 'downloading' })
    $code = Invoke-Logged $Uv @('venv', '--clear', '--managed-python', '--python', '3.12', $Venv)
    if ($code -or -not (Test-Venv)) {
        if (-not (Test-Reachable 'https://github.com')) { Stop-Step 'python' 'noNetwork' @('github.com') }
        Stop-Step 'python' 'toolFailed' @($Log)
    }
    Send 'python' 'ok' 'installed'
}

function Install-Packages {
    Send 'packages' 'running' 'installing'
    $lock = Join-Path $Root 'app\requirements.lock'
    $code = Invoke-Logged $Uv @('pip', 'sync', '--python', $Python, '--require-hashes', $lock)
    if (-not $code) { $code = Invoke-Logged $Python @('-c', 'import neutts, numpy, soundfile, huggingface_hub') }
    if ($code) {
        if (-not (Test-Reachable 'https://pypi.org')) { Stop-Step 'packages' 'noNetwork' @('pypi.org') }
        Stop-Step 'packages' 'toolFailed' @($Log)
    }
    $count = @(Select-String -Path $lock -Pattern '^[A-Za-z0-9]').Count
    Send 'packages' 'ok' 'packagesOk' @($count)
}

function Invoke-Steps {
    # steps.py writes its events to the same file; in a console they are shown from here.
    $ErrorActionPreference = 'Continue'
    & $Python (Join-Path $PSScriptRoot 'steps.py') --events $Events 2>&1 | ForEach-Object {
        $line = "$_"
        [IO.File]::AppendAllText($Log, "$line`n", $Utf8)
        if (-not $Quiet -and $line.StartsWith('{"step"')) { Show-Event ($line | ConvertFrom-Json) }
    }
    return $LASTEXITCODE
}

function New-Shortcut {
    Send 'shortcut' 'running' 'working'
    if ($NoShortcut) { return Send 'shortcut' 'ok' 'shortcutSkip' }
    try {
        $shell = New-Object -ComObject WScript.Shell
        $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Local Audio TTS.lnk'))
        $link.TargetPath = Join-Path $Root 'Start Local Audio TTS.bat'
        $link.WorkingDirectory = $Root
        $link.IconLocation = Join-Path $PSScriptRoot 'icon.ico'
        $link.Description = 'Local Audio TTS'
        $link.Save()
        Send 'shortcut' 'ok' 'shortcutOk'
    } catch { Send 'shortcut' 'warn' 'shortcutBad' }
}

if (-not $Events) { $Events = [IO.Path]::GetTempFileName() }
try {
    New-Item -ItemType Directory -Force $Tools | Out-Null
    [IO.File]::WriteAllText($Log, "$(Get-Date -Format s) $Root`n", $Utf8)
} catch { Stop-Step 'disk' 'folderBad' }
# uv keeps to this folder, uses Windows' certificates (company networks) and leaves no trace elsewhere.
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Tools 'python'
$env:UV_CACHE_DIR = Join-Path $Tools 'cache'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_PYTHON_INSTALL_BIN = '0'
$env:UV_NATIVE_TLS = '1'
$env:UV_SYSTEM_CERTS = '1'
$env:UV_NO_CONFIG = '1'
$env:UV_NO_PROGRESS = '1'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = ''
$env:PYTHONHOME = ''
try { [Console]::OutputEncoding = $Utf8 } catch { }  # no console behind the window

function Remove-Cache {
    if (Test-Path $env:UV_CACHE_DIR) { Remove-Item $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue }
}

if (-not $Quiet) { Write-Host "`n  $($Texts.title)`n  $($Texts.credit)`n" }
$current = 'windows'
try {
    if ($UpdateFor) {
        # From a copy of the components in use, so that only what changed is downloaded.
        $current = 'packages'
        robocopy (Join-Path $App '.venv') $Venv /MIR /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
        Install-Uv; Install-Python; Install-Packages
        Remove-Cache
        exit 0
    }
    Test-Computer
    $current = 'tools'; Install-Uv
    $current = 'python'; Install-Python
    $current = 'packages'; Install-Packages
    $current = 'account'
    if (Invoke-Steps) { exit 1 }
    $current = 'shortcut'; New-Shortcut
    Remove-Cache
    Remove-Item (Join-Path $Root '.update\needs-installer') -ErrorAction SilentlyContinue
    Send 'all' 'ok' 'doneQuiet'
    if (-not $Quiet) {
        Write-Host "`n  $($Texts.doneTitle). $($Texts.doneQuiet)`n" -ForegroundColor Green
        if (-not $NoLaunch) { Start-Process (Join-Path $Root 'Start Local Audio TTS.bat') -WorkingDirectory $Root }
    }
} catch {
    [IO.File]::AppendAllText($Log, "$($_ | Out-String)`n", $Utf8)
    Stop-Step $current 'raw' @("$($_.Exception.Message)")
}
