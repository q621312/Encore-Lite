#!/usr/bin/env python3
"""Prepare public dependencies and build the on-device EncoreApps16 library.

  build_lite.py              iOS 16 library (build/mobile/EncoreApps16.dylib)
  build_lite.py --ios15      iOS 15.6 (19G71) library (build/ios15/19G71/compat/EncoreApps16.dylib)
"""
import argparse
from pathlib import Path
import subprocess
import sys
import shutil

import build_local_compat as base

SCRIPTS = Path(__file__).resolve().parent
BUILD = base.ROOT / 'build'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=BUILD / 'ios16-cache/dyld_shared_cache_arm64',
                        help='main iOS 16 dyld shared cache file with its subcaches alongside')
    parser.add_argument('--prepared', action='store_true', help='Use already generated declarations')
    parser.add_argument('--ios15', action='store_true', help='Build the iOS 15.6 (19G71) host library')
    parser.add_argument('--check-inputs', action='store_true', help='Check all known local prerequisites without compiling')
    args = parser.parse_args()
    if not args.prepared and not args.cache.is_file():
        parser.error(f'No iOS 16 cache at {args.cache}. Pass --cache /path/to/dyld_shared_cache_arm64')
    if not (base.OPUS / 'lib/libopus.a').is_file():
        parser.error(f'Opus static library not found at {base.OPUS / "lib/libopus.a"}. Install it with brew install opus or set ENCORE_OPUS_PREFIX.')

    if args.ios15:
        required = [
            BUILD / 'ios15/19G71/tbds/Foundation.tbd',
            BUILD / 'ios15/19G71/tbds/UIKit.tbd',
            BUILD / 'ios15/19G71/tbds/SwiftUI.tbd',
            BUILD / 'ios15/19G71/tbds/libswiftCore.dylib.tbd',
            BUILD / 'ios15/19G71/tbds/libswiftFoundation.dylib.tbd',
        ]
        if args.prepared:
            required.append(BUILD / 'sdk131/ios16_tbds/SwiftUI.tbd')
        missing = [path for path in required if not path.is_file() or path.stat().st_size == 0]
        missing += [base.ROOT / path for path in base.missing_mobile_inputs()]
        tools = ('xcrun', 'swiftc', 'clang', 'codesign', 'nm')
        missing_tools = [tool for tool in tools if shutil.which(tool) is None]
        if missing or missing_tools:
            details = [str(path.relative_to(base.ROOT)) if path.is_relative_to(base.ROOT) else str(path)
                       for path in missing]
            details += ['missing executable: ' + tool for tool in missing_tools]
            parser.error('iOS 15 build prerequisites are incomplete:\\n  ' + '\\n  '.join(details))
    elif args.check_inputs:
        parser.error('--check-inputs is currently intended for --ios15')

    def run(*args):
        subprocess.run(args, check=True, cwd=base.ROOT)

    swift = BUILD / 'modern/swiftrt/swift-6.4.2'
    runtime_sources = (
        'include/swift/RemoteInspection/Records.h',
        'stdlib/public/LLVMSupport/SmallVector.cpp',
        'stdlib/public/stubs/Unicode/UnicodeData.cpp',
        'lib/Demangling/Demangler.cpp',
    )
    if not all((swift / path).is_file() for path in runtime_sources):
        run('bash', SCRIPTS / 'modern/swiftrt/fetch_sources.sh')
    missing_runtime = [path for path in runtime_sources if not (swift / path).is_file()]
    if missing_runtime:
        parser.error('Swift 6.4.2 runtime source checkout is incomplete:\\n  ' + '\\n  '.join(missing_runtime))

    if args.check_inputs:
        print('iOS 15 library prerequisites: PASS')
        print('Opus:', base.OPUS / 'lib/libopus.a')
        print('iOS 15 declarations:', BUILD / 'ios15/19G71/tbds')
        if args.prepared:
            print('iOS 16 declarations:', BUILD / 'sdk131/ios16_tbds')
        print('Swift runtime sources:', ', '.join(runtime_sources))
        print('Xcode tools:', ', '.join(tools))
        sys.exit(0)
    if not args.prepared:
        run(sys.executable, SCRIPTS / 'build_ios16_tbds.py', '--cache', args.cache.resolve())
    run(sys.executable, SCRIPTS / 'build_mobile.py', *(['--ios15'] if args.ios15 else []))
    print(BUILD / ('ios15/19G71/compat/EncoreApps16.dylib' if args.ios15 else 'mobile/EncoreApps16.dylib'))


if __name__ == '__main__':
    main()
