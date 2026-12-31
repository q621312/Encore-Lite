#!/usr/bin/env python3
"""Create iOS 15 linker stubs from the split iOS 15 dyld shared cache.

Use blacktop/ipsw to extract individual Mach-O images from the host cache.
Names are full install paths so framework binaries are resolved unambiguously.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

LIBRARIES = (
    ("UIKit", "/System/Library/Frameworks/UIKit.framework/UIKit"),
    ("Foundation", "/System/Library/Frameworks/Foundation.framework/Foundation"),
    ("SwiftUI", "/System/Library/Frameworks/SwiftUI.framework/SwiftUI"),
    ("libswiftCore.dylib", "/usr/lib/swift/libswiftCore.dylib"),
    ("libswiftFoundation.dylib", "/usr/lib/swift/libswiftFoundation.dylib"),
)


def run(command):
    subprocess.run([str(part) for part in command], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True,
                        help="Main dyld_shared_cache_arm64[e] file; sidecars must remain beside it")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    ipsw = shutil.which("ipsw")
    tapi = shutil.which("tapi")
    xcrun = shutil.which("xcrun")
    if not tapi and not xcrun:
        parser.error("missing executable: xcrun/tapi (Xcode command line tools)")
    tapi_command = [tapi] if tapi else [xcrun, "tapi"]
    if not ipsw:
        parser.error("missing executable: ipsw (install blacktop/tap/ipsw)")
    if not args.cache.is_file():
        parser.error(f"dyld cache not found: {args.cache}")

    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="encore-ios15-tbd-") as temporary:
        temporary = Path(temporary)
        for filename, install_path in LIBRARIES:
            extracted = temporary / filename
            extracted.mkdir()
            run([ipsw, "dyld", "extract", args.cache, install_path, "--output", extracted])
            candidates = [path for path in extracted.rglob("*") if path.is_file()]
            if len(candidates) != 1:
                raise RuntimeError(
                    f"{install_path}: expected one extracted Mach-O, found {len(candidates)}"
                )
            output = args.out / f"{filename}.tbd"
            run([*tapi_command, "stubify", "--filetype=tbd-v4", "-o", output, candidates[0]])
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError(f"{install_path}: TAPI did not create {output}")
            print(f"created {output} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
