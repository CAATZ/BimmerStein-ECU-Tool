"""Public Windows updates. Trust comes from the installed release, never the feed."""
import base64
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

REPO = "CAATZ/BimmerStein-ECU-Tool"
FEED = f"https://raw.githubusercontent.com/{REPO}/main/updates/windows.json"
HOSTS = {"raw.githubusercontent.com", "github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com"}
LIMIT = 256 * 1024
TARGETS = ("Windows-x86", "Windows-x64", "Windows7-x86", "Windows7-x64")


def version(value):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:b([1-9]\d*))?", value, re.ASCII)
    if not match:
        raise ValueError("Unsupported version")
    major, minor, patch, beta = match.groups()
    return int(major), int(minor), int(patch), beta is None, int(beta or 0)


def verify_signature(modulus, payload, signature):
    """Windows CNG RSA PKCS#1 SHA-256, public exponent 65537. No bundled crypto DLL."""
    n = base64.b64decode(modulus, validate=True)
    if len(n) not in (384, 512) or len(signature) != len(n):
        return False
    blob = struct.pack("<6I", 0x31415352, len(n)*8, 3, len(n), 0, 0) + b"\x01\x00\x01" + n
    api = ctypes.WinDLL("bcrypt.dll", use_last_error=True)
    alg, key = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if api.BCryptOpenAlgorithmProvider(ctypes.byref(alg), "RSA", None, 0):
            raise OSError("RSA unavailable")
        if api.BCryptImportKeyPair(alg, None, "RSAPUBLICBLOB", ctypes.byref(key),
                                   blob, len(blob), 0):
            raise ValueError("Invalid public key")
        padding = ctypes.c_wchar_p("SHA256")
        digest = hashlib.sha256(payload).digest()
        return api.BCryptVerifySignature(key, ctypes.byref(padding), digest, len(digest),
                                         signature, len(signature), 2) == 0
    finally:
        if key:
            api.BCryptDestroyKey(key)
        if alg:
            api.BCryptCloseAlgorithmProvider(alg, 0)


@dataclass(frozen=True)
class Build:
    current: str
    target: str
    keys: tuple
    installed: bool

    @property
    def kind(self):
        return "setup" if self.installed else "portable"


def installed_here(root, target):
    import winreg
    view = winreg.KEY_WOW64_64KEY if target.endswith("x64") else winreg.KEY_WOW64_32KEY
    key = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
           r"\{2FB57080-7F5F-4C36-B723-55377DC11A55}_is1")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | view) as reg:
            directory = winreg.QueryValueEx(reg, "InstallLocation")[0]
            return bool(directory) and root.samefile(directory)
    except OSError:
        return False


def load_build(root):
    try:
        data = json.loads((root / "RELEASE-METADATA.json").read_text("utf-8-sig"))
        config = data["windows_updates"]
        target = config["target"]
        keys = config["rsa_moduli"]
        version(data["version"])
        if (config["channel"] != "public" or target not in TARGETS or
                not target.endswith("x64" if struct.calcsize("P") == 8 else "x86") or
                not isinstance(keys, list) or not keys):
            return None
        return Build(data["version"], target, tuple(keys), installed_here(root, target))
    except (OSError, ValueError, KeyError, TypeError):
        return None


@dataclass(frozen=True)
class Package:
    release: str
    notes: str
    filename: str
    size: int
    digest: str
    tag: str

    @property
    def url(self):
        return f"https://github.com/{REPO}/releases/download/{self.tag}/{self.filename}"


def select(raw, build):
    if len(raw) > LIMIT:
        raise ValueError("Oversize feed")
    envelope = json.loads(raw)
    payload = base64.b64decode(envelope["payload"], validate=True)
    signature = base64.b64decode(envelope["signature"], validate=True)
    if not any(verify_signature(key, payload, signature) for key in build.keys):
        raise ValueError("Invalid signature")
    data = json.loads(payload)
    if data["schema"] != 1 or data["product"] != REPO or data["channel"] != "public":
        raise ValueError("Unexpected feed")
    release = data["version"]
    if version(release) <= version(build.current):
        return None
    suffix = "-Setup.exe" if build.installed else ".zip"
    name = f"BimmerStein-ECU-Tool-{release}-{build.target}{suffix}"
    if name not in data["files"]:
        raise LookupError("No compatible package")
    item = data["files"][name]
    if (type(item["size"]) is not int or not 0 < item["size"] < 2**31
            or not re.fullmatch("[a-f0-9]{64}", item["sha256"])
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", data["tag"])
            or not isinstance(data["notes"], str)):
        raise ValueError("Invalid package")
    return Package(release, data["notes"], name, item["size"], item["sha256"], data["tag"])


class RunningGuard:
    """Paired with Inno AppMutex and its file-replacement guard."""
    def __init__(self):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateMutexW.restype = self.api.OpenMutexW.restype = ctypes.c_void_p
        self.handle = self.api.CreateMutexW(None, False, r"Global\BimmerSteinECUToolRunning")
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def installing(self):
        handle = self.api.OpenMutexW(0x100000, False, r"Global\BimmerSteinECUToolInstalling")
        if handle:
            self.api.CloseHandle(ctypes.c_void_p(handle))
            return True
        return ctypes.get_last_error() != 2

    def close(self):
        self.api.CloseHandle(ctypes.c_void_p(self.handle))


def launch(path, package, build, root):
    if (not build.installed or load_build(root) != build or path.name != package.filename
            or not verified(path, package)):
        raise ValueError("Installation no longer matches")
    subprocess.Popen([str(path), "/NOCLOSEAPPLICATIONS", "/NORESTART", "/DIR="+str(root)],
                     cwd=str(path.parent))


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in HOSTS:
            raise ValueError("Unexpected redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    return urllib.request.build_opener(Redirects()).open(url, timeout=15)


def check():
    with fetch(FEED) as response:
        return response.read(LIMIT + 1)


def verified(path, package):
    if not path.is_file() or path.stat().st_size != package.size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(256 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == package.digest


def download(package, cache, cancelled, progress):
    cache.mkdir(parents=True, exist_ok=True)
    final = cache / package.filename
    if verified(final, package):
        return final
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache, suffix=".part", delete=False) as output:
            temp = Path(output.name)
            with fetch(package.url) as response:
                while not cancelled.is_set():
                    block = response.read(128 * 1024)
                    if not block:
                        break
                    if output.tell() + len(block) > package.size:
                        raise ValueError("Oversize download")
                    output.write(block)
                    progress(output.tell())
        if cancelled.is_set():
            return None
        progress(-1)
        if not verified(temp, package):
            raise ValueError("Package verification failed")
        if cancelled.is_set():
            return None
        os.replace(temp, final)
        return final
    finally:
        if temp and temp.exists():
            temp.unlink()
