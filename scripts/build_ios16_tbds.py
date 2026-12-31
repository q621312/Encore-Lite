#!/usr/bin/env python3
"""Add export stubs (.tbd) for iOS 16 libraries that build/sdk131/ios16_tbds lacks, read from the dyld cache.

  build_ios16_tbds.py [--cache PATH]

rewrite_app treats a library without a stub as unknown: a symbol iOS 16 lacks there is neither redirected to
the overlay that does export it nor given a stand-in. Existing stubs are never overwritten.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts/modern/relink27'))
import dsc  # noqa: E402

CACHE = ROOT / 'build/ios16-cache/dyld_shared_cache_arm64'   # copied from the phone's OS cryptex
OUT = ROOT / 'build/sdk131/ios16_tbds'


def exports(cache, path, seen=None):
    """Names a load of path provides: its own export trie and whatever it re-exports."""
    seen = seen if seen is not None else set()
    if path in seen or path not in cache.by_path:
        return set()
    seen.add(path)
    image = cache.by_path[path].parse()
    names = set(image.exports())
    for kind, dep in ((d[0], d[1]) for d in image.deps):
        if kind == 'reexport':
            names |= exports(cache, dep, seen)
    return names


EXTRA_LIBRARIES = {
    '/usr/lib/libSystem.B.dylib', '/usr/lib/libc++.1.dylib',
    '/usr/lib/libobjc.A.dylib', '/usr/lib/libicucore.A.dylib', '/usr/lib/libcompression.dylib',
}


def wanted(path):
    if path in EXTRA_LIBRARIES or path.startswith('/usr/lib/swift/'):
        return True
    parts = path.split('/')
    return (path.startswith(('/System/Library/Frameworks/', '/System/Library/PrivateFrameworks/'))
            and len(parts) >= 3 and parts[-2] == parts[-1] + '.framework')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', type=Path, default=CACHE)
    ap.add_argument('--out', type=Path, default=OUT, help='Separate output directory for each host release')
    args = ap.parse_args()
    cache = dsc.Cache(str(args.cache))
    args.out.mkdir(parents=True, exist_ok=True)
    written = 0
    wanted_paths = []
    empty_exports = []
    existing = 0
    for path in sorted(cache.by_path):
        target = args.out / (path.rsplit('/', 1)[-1] + '.tbd')
        if not wanted(path):
            continue
        wanted_paths.append(path)
        if target.exists():
            existing += 1
            continue
        names = sorted(exports(cache, path))
        if not names:
            empty_exports.append(path)
            continue
        target.write_text("--- !tapi-tbd\ntbd-version: 4\ntargets: [ arm64-ios ]\ninstall-name: '%s'\nexports:\n"
                          "  - targets: [ arm64-ios ]\n    symbols: [ %s ]\n...\n"
                          % (path, ', '.join("'%s'" % n for n in names)))
        written += 1
    print('dyld cache images: %d' % len(cache.by_path))
    print('candidate framework/system libraries: %d' % len(wanted_paths))
    print('candidates with no parsed exports: %d' % len(empty_exports))
    print('candidates already present: %d' % existing)
    for label, paths in (("candidate samples", wanted_paths), ("empty-export samples", empty_exports)):
        for path in paths[:12]:
            print('%s: %s' % (label, path))
    print('wrote %d stubs into %s' % (written, args.out))


if __name__ == '__main__':
    main()
