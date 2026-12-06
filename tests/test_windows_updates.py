import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import shutil
import threading

import pytest

import app_updates as u

ROOT = Path(__file__).resolve().parents[1]
BUILD = u.Build("0.1.0b9", "Windows-x64", (), True)
DATA = b"sample package"
PACKAGE = u.Package("0.1.0b10", "Release notes", "sample.exe", len(DATA),
                    hashlib.sha256(DATA).hexdigest(), "v0.1.0b10")


@pytest.mark.skipif(os.name != "nt", reason="Windows CNG")
def test_real_release_signer_and_client(tmp_path):
    name = "BimmerStein-ECU-Tool-0.1.0b10-Windows-x64-Setup.exe"
    (tmp_path/name).write_bytes(DATA)
    script = r"""
    $ErrorActionPreference='Stop'
    . "$env:PROJECT\packaging\windows_updates.ps1"
    $rsa=[Security.Cryptography.RSACng]::new(3072)
    try {
        $request = [Security.Cryptography.X509Certificates.CertificateRequest]::new(
            'CN=Offline test', $rsa, [Security.Cryptography.HashAlgorithmName]::SHA256,
            [Security.Cryptography.RSASignaturePadding]::Pkcs1)
        $cert = $request.CreateSelfSigned([DateTimeOffset]::Now.AddMinutes(-1), [DateTimeOffset]::Now.AddDays(1))
        [IO.File]::WriteAllBytes((Join-Path $PWD 'test.cer'), $cert.RawData)
        (New-UpdateConfig @('test.cer') 'Windows-x64').rsa_moduli[0]
        New-WindowsFeed '0.1.0b10' 'v0.1.0b10' 'Notes' @($env:PACKAGE) $rsa
        try { New-WindowsFeed '0.1.0b10' 'v0.1.0b10' 'Notes' @('unrelated.zip') $rsa }
        catch { return }
        throw 'Accepted a private package'
    } finally { $rsa.Dispose() }
    """
    (tmp_path/"unrelated.zip").write_bytes(DATA)
    output = subprocess.check_output([shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                     cwd=tmp_path, env=dict(os.environ, PROJECT=str(ROOT), PACKAGE=name),
                                     text=True)
    key, raw = output.strip().splitlines()
    build = u.Build(BUILD.current, BUILD.target, (key,), True)
    package = u.select(raw, build)
    assert package.filename == name and package.digest == PACKAGE.digest
    assert u.select(raw, u.Build(package.release, BUILD.target, (key,), True)) is None
    for target, installed in [("Windows7-x64", True), ("Windows-x86", True), (BUILD.target, False)]:
        with pytest.raises(LookupError):
            u.select(raw, u.Build(BUILD.current, target, (key,), installed))
    envelope = json.loads(raw)
    envelope["payload"] = base64.b64encode(b"{}").decode()
    with pytest.raises(ValueError, match="signature"):
        u.select(json.dumps(envelope), build)


def test_private_build_and_version_order(tmp_path):
    assert u.version("0.1.0b9") < u.version("0.1.0b10") < u.version("0.1.0")
    assert u.load_build(tmp_path) is None
    (tmp_path/"RELEASE-METADATA.json").write_text(json.dumps({
        "version": BUILD.current, "windows_updates": {
            "channel": "private", "target": BUILD.target, "rsa_moduli": ["test"]}}))
    assert u.load_build(tmp_path) is None
    for url in ("http://github.com/file", "https://example.org/file"):
        with pytest.raises(ValueError):
            u.Redirects().redirect_request(None, None, 302, "", {}, url)


def test_download_integrity_cancel_and_handoff(tmp_path, monkeypatch):
    cancel = threading.Event()
    for content in (DATA[:-1], DATA+b"x", b"x"*len(DATA)):
        monkeypatch.setattr(u, "fetch", lambda url: io.BytesIO(content))
        with pytest.raises(ValueError):
            u.download(PACKAGE, tmp_path, cancel, lambda n: None)
        assert not list(tmp_path.iterdir())
    monkeypatch.setattr(u, "fetch", lambda url: io.BytesIO(DATA))
    assert u.download(PACKAGE, tmp_path, cancel, lambda n: cancel.set()) is None
    assert not list(tmp_path.iterdir())
    cancel.clear()
    path = u.download(PACKAGE, tmp_path, cancel, lambda n: None)
    launches = []
    monkeypatch.setattr(u, "load_build", lambda root: BUILD)
    monkeypatch.setattr(u.subprocess, "Popen", lambda args, **kw: launches.append(args))
    u.launch(path, PACKAGE, BUILD, tmp_path)
    assert "/NOCLOSEAPPLICATIONS" in launches[0]
    path.write_bytes(b"x"*len(DATA))
    with pytest.raises(ValueError):
        u.launch(path, PACKAGE, BUILD, tmp_path)
    assert len(launches) == 1
