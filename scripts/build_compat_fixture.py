#!/usr/bin/env python3
"""Build the signed EncoreCompatFixture.app / IPA for iOS 15.6.

The fixture is compiled as an iOS 16-targeted Swift app. Its test imports are
bound to the embedded EncoreApps16.dylib through a test-only link stub; all
other imports are linked against the iOS 15.6 provider declarations.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import os
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from apple_platform import target_platform  # noqa: E402
from client_linkage import client_linkage  # noqa: E402

SOURCE = ROOT / 'diagnostics/compat-fixture'
LIBRARY = ROOT / 'build/ios15/19G71/compat/EncoreApps16.dylib'
IOS15 = ROOT / 'build/ios15/19G71/tbds'
WORK = ROOT / 'build/compat-fixture'
NAME = 'EncoreCompatFixture'
LINK = '@loader_path/Frameworks/EncoreApps16.dylib'
ABSENT_AUTOLINK_FRAMEWORKS = ('CoreTransferable', 'SwiftUICore', 'Symbols', 'UIUtilities')
FONT_IMPORT = '_$s7SwiftUI4FontV6system4size6weight6designAC12CoreGraphics7CGFloatV_AC6WeightVSgAC6DesignOSgtFZ'
WEAK_TEST_IMPORTS = {
    '_$s5UIKit25UIBackgroundConfigurationV8listCellACyFZ',
    '_$s5UIKit26UIListContentConfigurationV6headerACyFZ',
}
EXPECTED_TEST_IMPORTS = {
    '_$s10Foundation6LocaleV6RegionV13stringLiteralAESS_tcfC',
    '_$s10Foundation6LocaleV6RegionV2eeoiySbAE_AEtFZ',
    '_$s10Foundation6LocaleV6RegionV9hashValueSivg',
    '_$s10Foundation6LocaleV6RegionVSEAAMc',
    '_$s10Foundation6LocaleV6RegionVSeAAMc',
    '_$s10Foundation3URLV4host14percentEncodedSSSgSb_tF',
    '_$s10Foundation3URLV4path14percentEncodedSSSb_tF',
    '_$s10Foundation3URLV4user14percentEncodedSSSgSb_tF',
    '_$s10Foundation3URLV5query14percentEncodedSSSgSb_tF',
    '_$s10Foundation3URLV8fragment14percentEncodedSSSgSb_tF',
    '_$s10Foundation3URLV8password14percentEncodedSSSgSb_tF',
    '_$s5UIKit25UIBackgroundConfigurationV8listCellACyFZ',
    '_$s5UIKit26UIListContentConfigurationV6headerACyFZ',
    FONT_IMPORT,
}


def run(args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def output(*args):
    return subprocess.check_output([str(a) for a in args], text=True)


def read_symbols(path):
    text = path.read_text(errors='ignore')
    names = set()
    for block in re.findall(r'symbols:\s*\[(.*?)\]', text, re.S):
        names.update(re.findall(r"'([^']+)'", block))
    return names


def old_provider_table():
    by_install = {}
    by_symbol = set()
    for tbd in IOS15.glob('*.tbd'):
        text = tbd.read_text(errors='ignore')
        match = re.search(r"install-name:\s*'([^']+)'", text)
        if not match:
            continue
        symbols = read_symbols(tbd)
        by_install[match.group(1)] = symbols
        by_symbol |= symbols
    return by_install, by_symbol


def make_ios15_link_tree(dst, by_install):
    for tbd in IOS15.glob('*.tbd'):
        text = tbd.read_text(errors='ignore')
        match = re.search(r"install-name:\s*'([^']+)'", text)
        if not match:
            continue
        install = match.group(1)
        targets = []
        if install.startswith(('/System/Library/Frameworks/', '/System/Library/PrivateFrameworks/')):
            targets.append(dst / (install.lstrip('/') + '.tbd'))
        elif install.startswith('/usr/lib/'):
            base = dst / install.lstrip('/')
            if install.endswith('.dylib'):
                stem = base.name[:-len('.dylib')]
                targets.append(base.with_name(base.name + '.tbd'))
                targets.append(base.with_name(stem + '.tbd'))
                for suffix in ('.A', '.B'):
                    if stem.endswith(suffix):
                        targets.append(base.with_name(stem[:-len(suffix)] + '.tbd'))
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                os.symlink(tbd.resolve(), target)


def load_commands(path):
    data = path.read_bytes()
    if struct.unpack_from('<I', data, 0)[0] != 0xfeedfacf:
        raise ValueError(f'Expected thin arm64 Mach-O at {path}')
    result = []
    offset = 32
    for _ in range(struct.unpack_from('<I', data, 16)[0]):
        command, size = struct.unpack_from('<II', data, offset)
        if command in (0xC, 0x80000018, 0x8000001F, 0x20, 0x80000023):
            start = offset + struct.unpack_from('<I', data, offset + 8)[0]
            end = data.index(b'\0', start)
            result.append((command == 0x80000018, data[start:end].decode()))
        offset += size
    return result


def expected_test_imports(imports):
    selected = set()
    for symbol in imports:
        if symbol.startswith('_$s10Foundation6LocaleV6RegionV'):
            selected.add(symbol)
        elif symbol.startswith('_$s10Foundation3URLV') and '14percentEncoded' in symbol:
            selected.add(symbol)
        elif symbol in WEAK_TEST_IMPORTS or symbol == FONT_IMPORT:
            selected.add(symbol)
    return selected


def audit(executable, encore_exports, by_install, old_symbols, test_imports, stub_symbols):
    linkage = client_linkage(executable)
    if LINK not in linkage['ord_libs']:
        raise ValueError('Fixture does not link against the embedded EncoreApps16.dylib')
    entries = linkage['entries']
    bound = [entry for entry in entries if entry['libpath'] == LINK]
    bound_names = {entry['name'] for entry in bound}
    missing_bound = stub_symbols - bound_names
    if missing_bound:
        raise ValueError('Test stub symbols not bound to EncoreApps16: ' + ', '.join(sorted(missing_bound)))
    unexpected = bound_names - stub_symbols
    if unexpected:
        raise ValueError('Unexpected imports bound to EncoreApps16: ' + ', '.join(sorted(unexpected)))
    for entry in bound:
        if entry['name'] not in encore_exports:
            raise ValueError(f'EncoreApps16 does not export {entry["name"]}')
        want_weak = entry['name'] in WEAK_TEST_IMPORTS
        if entry['weak'] != want_weak:
            raise ValueError(f'Wrong weak flag for {entry["name"]}: got {entry["weak"]}, want {want_weak}')

    weak_missing = []
    for entry in entries:
        if entry['libpath'] == LINK:
            continue
        provider = entry['libpath']
        known = by_install.get(provider)
        if known is None:
            if not entry['weak']:
                raise ValueError(f'Strong import from absent iOS 15.6 provider {provider}: {entry["name"]}')
            weak_missing.append((entry['name'], provider))
            continue
        if entry['name'] not in known:
            if entry['weak']:
                weak_missing.append((entry['name'], provider))
            else:
                raise ValueError(f'Mandatory import missing from {provider} on iOS 15.6: {entry["name"]}')

    for weak, path in load_commands(executable):
        if path == LINK:
            if weak:
                raise ValueError('Fixture links EncoreApps16 weakly')
        elif path not in by_install and not weak:
            raise ValueError(f'Strong load command absent from iOS 15.6 providers: {path}')

    vtool = output('xcrun', 'vtool', '-show-build', executable)
    if not re.search(r'platform\s+IOS\s+minos\s+15\.6\s', vtool):
        raise ValueError('Fixture Mach-O is not marked minos 15.6')
    return linkage, weak_missing


def sign(path, entitlements=None):
    ldid = shutil.which('ldid')
    if ldid:
        for extra in (['-Cadhoc'], []):
            result = subprocess.run([ldid, *extra, *([f'-S{entitlements}'] if entitlements else []), str(path)],
                                    capture_output=True, text=True)
            if result.returncode == 0:
                return
        raise SystemExit(f'ldid failed to sign {path}')
    args = ['codesign', '-f', '-s', '-']
    if entitlements:
        args += ['--entitlements', str(entitlements)]
    run([*args, path])
    run(['codesign', '--verify', '--strict', path])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-inputs', action='store_true',
                        help='Check the library, declarations, fixture sources, and Apple tools without building')
    args = parser.parse_args()
    required = [
        LIBRARY,
        IOS15 / 'Foundation.tbd',
        IOS15 / 'UIKit.tbd',
        IOS15 / 'SwiftUI.tbd',
        IOS15 / 'libswiftCore.dylib.tbd',
        SOURCE / 'main.m',
        SOURCE / 'Fixture.swift',
        SOURCE / 'Info.plist',
        SOURCE / 'entitlements.plist',
    ]
    missing = [path for path in required if not path.is_file() or path.stat().st_size == 0]
    tools = ('xcrun', 'nm', 'ditto', 'codesign')
    missing_tools = [tool for tool in tools if shutil.which(tool) is None]
    if missing or missing_tools:
        details = [str(path.relative_to(ROOT)) for path in missing]
        details += ['missing executable: ' + tool for tool in missing_tools]
        raise SystemExit('iOS 15 fixture prerequisites are incomplete:\\n  ' + '\\n  '.join(details))
    sdk = output('xcrun', '--sdk', 'iphoneos', '--show-sdk-path').strip()
    if not Path(sdk).is_dir():
        raise SystemExit('Xcode iPhoneOS SDK is not available: ' + sdk)
    if args.check_inputs:
        print('iOS 15 fixture prerequisites: PASS')
        print('Compatibility library:', LIBRARY)
        print('iOS 15 declarations:', IOS15)
        print('iPhoneOS SDK:', sdk)
        print('Apple tools:', ', '.join(tools))
        return
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    sdk = output('xcrun', '--sdk', 'iphoneos', '--show-sdk-path').strip()
    encore_exports = set(output('nm', '-gjU', LIBRARY).splitlines())
    by_install, old_symbols = old_provider_table()
    link_tree = WORK / 'ios15-link'
    make_ios15_link_tree(link_tree, by_install)

    main_obj = WORK / 'main.o'
    swift_obj = WORK / 'Fixture.o'
    run(['xcrun', '--sdk', 'iphoneos', 'clang', '-target', 'arm64-apple-ios16.0', '-isysroot', sdk,
         '-mcpu=apple-a9', '-fobjc-arc', '-O2', '-Wall', '-Werror', '-c',
         SOURCE / 'main.m', '-o', main_obj])
    swift_flags = ['xcrun', '--sdk', 'iphoneos', 'swiftc', '-sdk', sdk,
                   '-target', 'arm64-apple-ios16.0', '-target-cpu', 'apple-a9',
                   '-swift-version', '5', '-O', '-parse-as-library', '-no-stdlib-rpath',
                   '-Xfrontend', '-disable-availability-checking',
                   '-Xfrontend', '-disable-concrete-type-metadata-mangled-name-accessors']
    for framework in ABSENT_AUTOLINK_FRAMEWORKS:
        swift_flags += ['-Xfrontend', '-disable-autolink-framework', '-Xfrontend', framework]
    run([*swift_flags, '-emit-object', SOURCE / 'Fixture.swift', '-o', swift_obj])

    imports = set(output('nm', '-ju', swift_obj).splitlines()) | set(output('nm', '-ju', main_obj).splitlines())
    test_imports = expected_test_imports(imports)
    missing_expected = EXPECTED_TEST_IMPORTS - test_imports
    if missing_expected:
        raise ValueError('Fixture did not reference expected typed imports: ' + ', '.join(sorted(missing_expected)))
    missing_from_encore = test_imports - encore_exports
    if missing_from_encore:
        raise ValueError('EncoreApps16 does not export test imports: ' + ', '.join(sorted(missing_from_encore)))
    # Anything else Encore provides and iOS 15.6 does not (ObjC retain/release thunks)
    # is also routed through the embedded library by the test-only stub.
    stub_symbols = test_imports | ((imports & encore_exports) - old_symbols)
    stub = WORK / 'EncoreApps16.tbd'
    entries = ',\n               '.join("'%s'" % name for name in sorted(stub_symbols))
    stub.write_text("--- !tapi-tbd\ntbd-version: 4\ntargets: [ arm64-ios ]\n"
                    f"install-name: '{LINK}'\nexports:\n  - targets: [ arm64-ios ]\n"
                    f"    symbols: [ {entries} ]\n...\n")

    executable = WORK / NAME
    frameworks = link_tree / 'System/Library/Frameworks'
    # Swift overlays are searched in the SDK before user -L paths, so pass the
    # iOS 15.6 overlay declarations directly to route moved Swift symbols.
    overlays = [IOS15 / 'libswiftFoundation.dylib.tbd', IOS15 / 'libswiftUIKit.dylib.tbd']
    run([*swift_flags, '-F', frameworks,
         '-L', link_tree / 'usr/lib/swift', '-L', link_tree / 'usr/lib',
         swift_obj, main_obj, stub, *overlays,
         '-framework', 'UIKit', '-framework', 'Foundation', '-o', executable])
    target_platform(executable, device=True, minimum=0x0f0600)
    linkage, weak_missing = audit(executable, encore_exports, by_install, old_symbols, test_imports, stub_symbols)

    stage = WORK / 'stage'
    payload = stage / 'Payload'
    app = payload / (NAME + '.app')
    embedded = app / 'Frameworks'
    embedded.mkdir(parents=True)
    shutil.copy2(SOURCE / 'Info.plist', app / 'Info.plist')
    shutil.copy2(LIBRARY, embedded / 'EncoreApps16.dylib')
    shutil.copy2(executable, app / NAME)
    sign(app / NAME, SOURCE / 'entitlements.plist')
    sign(embedded / 'EncoreApps16.dylib')

    ipa = WORK / (NAME + '.ipa')
    run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', 'Payload', ipa], cwd=stage)
    app_zip = WORK / (NAME + '.app.zip')
    run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', NAME + '.app', app_zip], cwd=payload)
    bound = sum(1 for entry in linkage['entries'] if entry['libpath'] == LINK)
    info = [
        f'{NAME} iOS 15.6 typed compatibility fixture',
        f'dylib_sha256 {sha256(LIBRARY.read_bytes()).hexdigest()}',
        f'ipa_sha256 {sha256(ipa.read_bytes()).hexdigest()}',
        f'exe_sha256 {sha256((app / NAME).read_bytes()).hexdigest()}',
        f'encore_bound_imports {bound}',
        f'weak_test_imports {len(WEAK_TEST_IMPORTS)}',
    ]
    if weak_missing:
        info.append('weak imports unresolved on iOS 15.6: ' + ', '.join(f'{n} ({p})' for n, p in weak_missing))
    info += [
        'install: unzip EncoreCompatFixture.ipa and copy Payload/EncoreCompatFixture.app into /Applications, or install the IPA with TrollStore/AppSync, then uicache.',
        'RootHide: put _TrollStoreLite beside the app if your installer does not create it.',
    ]
    (WORK / 'fixture-info.txt').write_text('\n'.join(info) + '\n')
    print('\n'.join(info))
    print(f'{len(test_imports)} test imports bound to {LINK}')


if __name__ == '__main__':
    main()
