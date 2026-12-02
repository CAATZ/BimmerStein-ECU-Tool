"""Stage the public profile's original DLLs before independently verifying the package."""

from pathlib import Path
import shutil
import sys

from verify_dist import _nuitka_msvc_runtime_sources


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    sources = _nuitka_msvc_runtime_sources(destination, staging=True)
    for name, (source, origin) in sources.items():
        shutil.copyfile(source, destination / name)
        print(f"{name}: {origin}")
