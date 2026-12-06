# Dot-source from release preparation. Only public RSA moduli enter the application.
function Get-UpdateModulus([System.Security.Cryptography.X509Certificates.X509Certificate2]$Certificate) {
    $rsa = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($Certificate)
    try {
        $p = $rsa.ExportParameters($false)
        if ($rsa.KeySize -notin 3072,4096 -or [Convert]::ToBase64String($p.Exponent) -ne 'AQAB') {
            throw 'Use RSA 3072 or 4096 with exponent 65537.'
        }
        [Convert]::ToBase64String($p.Modulus)
    } finally { if ($rsa) { $rsa.Dispose() } }
}

function New-UpdateConfig([string[]]$Certificates, [ValidateSet('Windows-x86','Windows-x64','Windows7-x86','Windows7-x64')][string]$Target) {
    $keys = @(foreach ($file in $Certificates) {
        if ([IO.Path]::GetExtension($file) -ne '.cer') { throw 'Supply public .cer files only.' }
        $cert = [Security.Cryptography.X509Certificates.X509Certificate2]::new((Resolve-Path -LiteralPath $file).Path)
        try { Get-UpdateModulus $cert } finally { $cert.Dispose() }
    })
    if (!$keys.Count) { throw 'Missing public update key.' }
    @{channel='public'; target=$Target; rsa_moduli=$keys}
}

function New-WindowsFeed([string]$Version, [string]$Tag, [string]$Notes, [string[]]$Files,
                         [Security.Cryptography.RSA]$Signer) {
    if ($Version -cnotmatch '^\d+\.\d+\.\d+(b[1-9]\d*)?$' -or
        $Tag -cnotmatch '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}$' -or !$Files.Count -or !$Notes.Trim()) {
        throw 'Supply a release version, tag, notes and final Windows packages.'
    }
    $public = $Signer.ExportParameters($false)
    if ($Signer.KeySize -notin 3072,4096 -or [Convert]::ToBase64String($public.Exponent) -ne 'AQAB') {
        throw 'Unsupported signing key.'
    }
    $assets = @{}
    foreach ($file in $Files) {
        $item = Get-Item -LiteralPath $file -ErrorAction Stop
        $pattern = '^BimmerStein-ECU-Tool-' + [regex]::Escape($Version) + '-Windows7?-(x86|x64)(-Setup\.exe|\.zip)$'
        if ($item.Name -cnotmatch $pattern -or $assets.ContainsKey($item.Name) -or
            $item.Length -le 0 -or $item.Length -ge 2GB) { throw "Invalid Windows package: $file" }
        $assets[$item.Name] = @{
            size=$item.Length
            sha256=(Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
        }
    }
    $data = @{schema=1; product='CAATZ/BimmerStein-ECU-Tool'; channel='public'
              version=$Version; tag=$Tag; notes=$Notes; files=$assets
              published=[DateTime]::UtcNow.ToString('o')}
    $bytes = [Text.Encoding]::UTF8.GetBytes(($data | ConvertTo-Json -Depth 5 -Compress))
    $signature = $Signer.SignData($bytes, [Security.Cryptography.HashAlgorithmName]::SHA256,
                                 [Security.Cryptography.RSASignaturePadding]::Pkcs1)
    $feed = @{payload=[Convert]::ToBase64String($bytes); signature=[Convert]::ToBase64String($signature)} |
        ConvertTo-Json -Compress
    if ($feed.Length -gt 262144) { throw 'Shorten the release notes.' }
    $feed
}
