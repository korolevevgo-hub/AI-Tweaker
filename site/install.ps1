# AI Tweaker for Windows x64. Works in Windows PowerShell 5.1 and PowerShell 7.
# Run with one target, e.g. codex, qwen, gigacode or report --html overview.html.
# The pinned release contains the server runtime and all plugin templates.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$version = '0.4.0'
$digest = '85761d889f41b86211ff3101cd4b18005abc1eb78d3874e9f40c857f42dfd82f'
$url = "https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v$version/ai-tweaker-plugins-$version-win32-amd64.tar.gz"
$market = 'ai-tweaker-local'
$pluginId = "ai-tweaker@$market"
$commands = @{
    codex = 'codex'; claude = 'claude'; droid = 'droid'; copilot = 'copilot'
    gemini = 'gemini'; gigacode = 'gigacode'; qwen = 'qwen'; antigravity = 'agy'
    kiro = 'kiro-cli'; devin = 'devin'; 'command-code' = 'cmd'
}
$discovery = @{ cursor = '.cursor\plugins\local'; vibe = '.vibe\plugins'; openhands = '.agents\plugins' }
$manual = @('mcp', 'kilo', 'zed', 'opencode', 'opencode-v1')
$targets = @($commands.Keys) + @($discovery.Keys) + $manual + @('kimi', 'vscode', 'report', 'agy')

if (!$args.Count -or $args -contains '--help' -or $args -contains '-h') {
    'AI Tweaker / Windows x64 / choose one target'
    ($targets | Sort-Object) -join ' | '
    '--lang en|ru   --html NEW.html   --no-report   --dry-run   --bundle FILE.tar.gz'
    return
}

# Use the same CLI grammar for a downloaded file and an in-memory script block.
$target = $null
$options = @{}
for ($i = 0; $i -lt $args.Count; $i++) {
    $word = [string]$args[$i]
    if ($word -in $targets -and !$target) {
        $target = $word.ToLowerInvariant()
        if ($target -eq 'agy') { $target = 'antigravity' }
    } elseif ($word -in @('--no-report', '--dry-run', '--lang', '--html', '--bundle')) {
        if ($options.ContainsKey($word)) { throw "Duplicate option $word." }
        if ($word -in @('--no-report', '--dry-run')) {
            $options[$word] = $true
        } else {
            $i++
            if ($i -ge $args.Count -or !([string]$args[$i]).Trim() -or $args[$i] -like '--*') {
                throw "Missing value for $word."
            }
            $options[$word] = [string]$args[$i]
        }
    } else { throw 'Choose one target and supported options. See --help.' }
}
if (!$target) { throw 'Choose one client or report. See --help.' }
if ($options['--lang'] -and $options['--lang'] -cnotin @('en', 'ru')) { throw 'Use --lang en or --lang ru.' }
if ($options['--no-report'] -and ($target -eq 'report' -or $options['--lang'] -or $options['--html'])) {
    throw '--no-report cannot be combined with report, --lang or --html.'
}
$runtimeInfo = 'System.Runtime.InteropServices.RuntimeInformation' -as [type]
if ([Environment]::OSVersion.Platform -ne 'Win32NT' -or ![Environment]::Is64BitProcess -or
    $env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64' -or
    ($runtimeInfo -and $runtimeInfo::OSArchitecture -ne 'X64')) {
    throw 'This build requires Windows x64 and a 64-bit PowerShell session.'
}

function Get-LocalPath([string]$Name) {
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Name)
    if ($full -notmatch '^[A-Za-z]:\\[^:]*$') { throw 'Choose a local file on a Windows drive.' }
    return $full
}

function Find-Client([string]$Name) {
    # Never resolve a shell alias, a project-local npm wrapper, or the Windows command processor.
    foreach ($entry in ($env:PATH -split ';')) {
        $dir = $entry.Trim('"')
        if ($dir -notmatch '^[A-Za-z]:[\\/]' -or $dir -match '[\\/]node_modules[\\/]\.bin[\\/]?$') { continue }
        foreach ($ext in @('.exe', '.cmd')) {
            if ($Name -eq 'cmd' -and $ext -eq '.exe') { continue }
            $candidate = [IO.Path]::Combine($dir, $Name + $ext)
            if ([IO.File]::Exists($candidate)) { return $candidate }
        }
    }
    throw "Could not find $Name on PATH. Install the client first, or use report for a standalone check."
}

function Invoke-SetupTool([string]$File, [string[]]$Arguments) {
    # .cmd shims are interpreted by cmd.exe. Avoid expansion of shell metacharacters.
    if ($File.EndsWith('.cmd', [StringComparison]::OrdinalIgnoreCase) -and
        (@($File) + $Arguments -match '["%&|<>^!\r\n]')) {
        throw 'Unsupported path for a Windows CLI shim.'
    }
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$([IO.Path]::GetFileName($File)) failed (exit $LASTEXITCODE)." }
}

function Assert-PlainDirectory([string]$Path) {
    $attrs = [IO.File]::GetAttributes($Path)
    if (!($attrs -band [IO.FileAttributes]::Directory) -or ($attrs -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing to install through a link or file at $Path."
    }
}

function Assert-MatchingTree([string]$Source, [string]$Destination) {
    Assert-PlainDirectory $Destination
    $files = [IO.Directory]::GetFileSystemEntries($Source)
    $message = "Existing files differ. Left them untouched at $Destination."
    if ($files.Length -ne [IO.Directory]::GetFileSystemEntries($Destination).Length) { throw $message }
    foreach ($file in $files) {
        $other = [IO.Path]::Combine($Destination, [IO.Path]::GetFileName($file))
        if ([IO.Directory]::Exists($file)) {
            Assert-MatchingTree $file $other
        } elseif (![IO.File]::Exists($other) -or
                  ([IO.File]::GetAttributes($other) -band [IO.FileAttributes]::ReparsePoint) -or
                  (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne
                  (Get-FileHash -LiteralPath $other -Algorithm SHA256).Hash) {
            throw $message
        }
    }
}

function Install-PluginFiles([string]$Source) {
    $parent = $userRoot
    Assert-PlainDirectory $parent
    foreach ($part in ($relativeParent -split '\\')) {
        $parent = [IO.Path]::Combine($parent, $part)
        [void][IO.Directory]::CreateDirectory($parent)
        Assert-PlainDirectory $parent
    }
    if ([IO.Directory]::Exists($root) -or [IO.File]::Exists($root)) {
        Assert-MatchingTree $Source $root
        return
    }
    # Stage on the destination volume. Directory.Move fails if a target appears meanwhile.
    $staging = [IO.Path]::Combine($parent, '.setup-' + [guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($staging)
    try {
        $next = [IO.Path]::Combine($staging, $name)
        Copy-Item -LiteralPath $Source -Destination $next -Recurse -Force
        [IO.Directory]::Move($next, $root)
    } finally { [IO.Directory]::Delete($staging, $true) }
}

function Register-Plugin {
    $nextStep = 'Restart your client and check its plugin list.'
    if ($target -eq 'codex') {
        if (!$known) { Invoke-SetupTool $cli @('plugin', 'marketplace', 'add', $root) }
        Invoke-SetupTool $cli @('plugin', 'add', $pluginId)
        $data = Invoke-SetupTool $cli @('plugin', 'list', '--marketplace', $market, '--json')
        $installed = ($data -join "`n" | ConvertFrom-Json).installed
        if (!($installed | Where-Object { $_.pluginId -eq $pluginId -and $_.installed -and $_.enabled -and $_.version -eq $version })) {
            throw "Codex did not confirm an enabled AI Tweaker $version."
        }
    } elseif ($target -in @('claude', 'droid', 'copilot')) {
        Invoke-SetupTool $cli @('plugin', 'marketplace', 'add', $root)
        $install = @('plugin', 'install', $pluginId)
        if ($target -eq 'droid') { $install += @('--scope', 'user') }
        Invoke-SetupTool $cli $install
    } elseif ($target -in @('qwen', 'gigacode', 'gemini')) {
        if ($target -eq 'gemini') { Invoke-SetupTool $cli @('extensions', 'validate', $root) }
        Invoke-SetupTool $cli @('extensions', 'install', $root)
        $listing = Invoke-SetupTool $cli @('extensions', 'list')
        $plain = ($listing -join "`n") -replace '\x1b\[[0-9;]*m', ''
        $label = [regex]::Escape("ai-tweaker ($version)")
        if ($plain -notmatch "(?m)^\s*(?:\u2713\s*)?$label\s*$") {
            throw "The client did not confirm AI Tweaker $version. Check its extension list."
        }
    } elseif ($target -eq 'antigravity') {
        Invoke-SetupTool $cli @('plugin', 'validate', $root)
        Invoke-SetupTool $cli @('plugin', 'install', $root)
    } elseif ($target -eq 'kiro') { Invoke-SetupTool $cli @('powers', 'install', $root) }
    elseif ($target -eq 'devin') { Invoke-SetupTool $cli @('plugins', 'install', '--local', $root) }
    elseif ($target -eq 'command-code') { Invoke-SetupTool $cli @('plugins', 'add', $root) }
    elseif ($target -eq 'cursor') { $nextStep = 'Run Developer: Reload Window.' }
    elseif ($target -eq 'vibe') { $nextStep = 'Run /reload-plugins.' }
    elseif ($target -eq 'kimi') { "In Kimi Code run /plugins install $root"; return }
    elseif ($target -eq 'vscode') { "VS Code / Chat: Install Plugin from Source / $root"; return }
    elseif ($target -in $manual) {
        "Merge this private entry into the client's MCP settings. Keep the existing servers."
        Invoke-SetupTool "$root\bin\ai-tweaker-mcp.exe" @('--config', $target)
        return
    }
    "AI Tweaker $version installed for $target. $nextStep"
}

if ($env:USERPROFILE -notmatch '^[A-Za-z]:[\\/]' -or ![IO.Directory]::Exists($env:USERPROFILE)) {
    throw 'Expected an existing local Windows user profile.'
}
$userRoot = Get-LocalPath $env:USERPROFILE
$format = 'agent-plugin'
$name = 'ai-tweaker'
if ($target -eq 'codex') { $format = 'codex'; $name = 'ai-tweaker-codex' }
elseif ($target -in @('claude', 'droid')) { $format = 'claude'; $name = $market }
elseif ($target -in @('gemini', 'qwen', 'gigacode', 'kimi', 'cursor', 'antigravity')) { $format = $target }
$base = if ($target -in $manual) { 'mcp' } else { $target }
$relativeParent = ".local\share\ai-tweaker\plugins\$version\$base"
if ($discovery.ContainsKey($target)) { $relativeParent = $discovery[$target] }
$root = "$userRoot\$relativeParent\$name"
$html = $null
$bundle = $null
if ($options['--html']) {
    $html = Get-LocalPath $options['--html']
    if ($html -notmatch '\.html?$' -or ![IO.Directory]::Exists([IO.Path]::GetDirectoryName($html)) -or
        [IO.File]::Exists($html) -or [IO.Directory]::Exists($html)) {
        throw 'Choose a new .html file in an existing directory. Nothing was overwritten.'
    }
}
if ($options['--bundle']) { $bundle = Get-LocalPath $options['--bundle'] }
if ($options['--dry-run']) {
    "Dry run / win32-amd64 / SHA-256 $digest"
    if ($bundle) { $bundle } else { $url }
    if ($target -ne 'report') { "$target -> $root" }
    if (!$options['--no-report']) { "Local overview $html" }
    return
}

$tar = "$env:SystemRoot\System32\tar.exe"
$curl = "$env:SystemRoot\System32\curl.exe"
if (![IO.File]::Exists($tar) -or (!$bundle -and ![IO.File]::Exists($curl))) {
    throw 'Use a Windows version with built-in tar.exe and curl.exe.'
}
$cli = if ($commands.ContainsKey($target)) { Find-Client $commands[$target] }
$tmp = [IO.Path]::Combine([IO.Path]::GetTempPath(), 'ait-' + [guid]::NewGuid().ToString('N'))
$utf8 = [Text.UTF8Encoding]::new($false)
$previousEncoding = [Console]::OutputEncoding
[void][IO.Directory]::CreateDirectory($tmp)
try {
    [Console]::OutputEncoding = $utf8
    Push-Location -LiteralPath $tmp
    try {
        $known = $null
        if ($target -eq 'codex') {
            $data = Invoke-SetupTool $cli @('plugin', 'marketplace', 'list', '--json')
            $known = ($data -join "`n" | ConvertFrom-Json).marketplaces | Where-Object { $_.name -eq $market }
            if ($known -and (!$known.root -or ![IO.Directory]::Exists($root) -or
                [IO.Path]::GetFullPath($known.root) -ne [IO.Path]::GetFullPath($root))) {
                throw 'A different ai-tweaker-local marketplace is registered. Review it in Codex before switching.'
            }
        }
        $archive = "$tmp\bundle.tar.gz"
        if ($bundle) {
            $file = Get-Item -LiteralPath $bundle -Force
            if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $file.Length -gt 128MB) {
                throw 'Expected a local plugin bundle.'
            }
            [IO.File]::Copy($bundle, $archive)
        } else {
            "Downloading AI Tweaker $version for Windows x64..."
            Invoke-SetupTool $curl @('-q', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
                '--max-time', '180', '--max-filesize', '134217728', '-o', $archive, $url)
        }
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $digest) {
            throw 'SHA-256 mismatch. Stopped before extracting the plugin.'
        }
        Invoke-SetupTool $tar @('-xzf', $archive, '-C', $tmp)
        $binary = "$tmp\bin\ai-tweaker-mcp.exe"
        if (![IO.File]::Exists($binary)) { throw 'Missing server in verified bundle.' }
        if ($target -ne 'report') {
            $source = "$tmp\clients\$format\$name"
            $plugin = $source
            if ($format -in @('codex', 'claude')) { $plugin += '\plugins\ai-tweaker' }
            Copy-Item -LiteralPath "$tmp\bin" -Destination "$plugin\bin" -Recurse -Force
            Install-PluginFiles $source
            Register-Plugin
        }
        if (!$options['--no-report']) {
            $scan = @('--report', 'overview')
            if ($options['--lang']) { $scan += @('--lang', $options['--lang']) }
            if (!$html) { Invoke-SetupTool $binary $scan }
            else {
                $data = Invoke-SetupTool $binary ($scan + @('--format', 'bundle'))
                $report = $data -join "`n" | ConvertFrom-Json
                $report.text
                $stream = [IO.File]::Open($html, 'CreateNew', 'Write', 'None')
                try {
                    $bytes = $utf8.GetBytes($report.html)
                    $stream.Write($bytes, 0, $bytes.Length)
                } finally { $stream.Dispose() }
                "HTML / $html"
            }
        }
    } finally { Pop-Location }
} finally {
    [Console]::OutputEncoding = $previousEncoding
    [IO.Directory]::Delete($tmp, $true)
}
