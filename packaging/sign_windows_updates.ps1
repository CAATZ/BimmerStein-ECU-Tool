# Offline release step. No upload or repository modification.
param(
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][string]$Tag,
    [Parameter(Mandatory)][string]$NotesFile,
    [Parameter(Mandatory)][string[]]$Files,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{40}$')][string]$CertificateThumbprint,
    [Parameter(Mandatory)][string]$OutputFile
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\windows_updates.ps1"
$cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$CertificateThumbprint"
$key = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($cert)
try {
    $notes = Get-Content -LiteralPath $NotesFile -Raw -Encoding UTF8
    $feed = New-WindowsFeed $Version $Tag $notes $Files $key
    [IO.File]::WriteAllText($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFile),
                            $feed, [Text.UTF8Encoding]::new($false))
} finally { if ($key) { $key.Dispose() } }
