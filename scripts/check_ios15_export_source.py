#!/usr/bin/env python3
"""Fail-fast source audit for the iOS 15 standalone IPA export path.

This is deliberately a source-level gate. It does not claim that an IPA was
built, that Mach-O dependencies resolve on a device, or that TrollStore launch
has passed.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text()


def require(condition, message, errors):
    if not condition:
        errors.append(message)


def main():
    errors = []
    control = read("tweak/package/control")
    version = re.search(r"^Version:\s*(.+)$", control, re.M)
    require(bool(version and version.group(1).strip() == "0.6.8"),
            "The source baseline is not Encore Lite 0.6.8.", errors)

    build_script = read("scripts/build_local_compat.py")
    require("def opus_prefix()" in build_script and
            "brew, '--prefix', 'opus'" in build_script and
            "'/usr/local/opt/opus'" in build_script and
            "'/opt/homebrew/opt/opus'" in build_script,
            "The mobile build must resolve Opus for both Intel and Apple Silicon Homebrew hosts.", errors)

    lite_script = read("scripts/build_lite.py")
    require("parser.add_argument('--check-inputs'" in lite_script and
            "base.missing_mobile_inputs()" in lite_script and
            "ios15/19G71/tbds/Foundation.tbd" in lite_script and
            "sdk131/ios16_tbds/SwiftUI.tbd" in lite_script and
            "missing executable: " in lite_script,
            "The iOS 15 library builder must fail fast on missing declarations, mobile sources, Opus, or Xcode tools.", errors)

    fixture_script = read("scripts/build_compat_fixture.py")
    require("parser.add_argument('--check-inputs'" in fixture_script and
            "IOS15 / 'UIKit.tbd'" in fixture_script and
            "SOURCE / 'Fixture.swift'" in fixture_script and
            "missing executable: " in fixture_script,
            "The iOS 15 compatibility fixture must validate its library, declarations, source files, and Apple tools before compiling.", errors)

    ios15_tbd_script = read("scripts/build_ios15_tbds.py")
    require("ipsw" in ios15_tbd_script and "dyld" in ios15_tbd_script and
            "tapi" in ios15_tbd_script and all(name in ios15_tbd_script for name in
            ("/System/Library/Frameworks/UIKit.framework/UIKit", "/System/Library/Frameworks/Foundation.framework/Foundation", "/System/Library/Frameworks/SwiftUI.framework/SwiftUI", "/usr/lib/swift/libswiftCore.dylib", "/usr/lib/swift/libswiftFoundation.dylib")),
            "The iOS 15 stub generator must use split-cache-aware IPSW extraction and TAPI for all required host libraries.", errors)

    baseline_script = read("scripts/ios15_baseline.sh")
    require("components=Cryptex1,SystemOS" in baseline_script and
            "component in key.split(',')" in baseline_script and
            "Optional restore component absent" in baseline_script and
            "ordered_paths = sorted(paths)" in baseline_script and
            "BuildIdentity contains multiple device/restore variants" in baseline_script and
            "required = {'OS'} if build == '19G71' else {'SystemOS'}" in baseline_script and
            "build_ios15_tbds.py" in baseline_script,
            "The iOS 16 restore-image extractor must handle combined or optional Cryptex1/SystemOS manifest components.", errors)
    require("dyld_shared_cache_arm64e" in baseline_script and "! -path '*/DriverKit/*'" in baseline_script,
            "The restore-image extractor must select the host cache and exclude DriverKit caches.", errors)

    system = read("tweak/ios15/system.h")
    require("ELCapExport" in system,
            "iOS 15 does not advertise ELCapExport.", errors)
    require(bool(re.search(r'\.runtimeHooks\s*=\s*""', system)),
            "iOS 15 runtimeHooks must remain empty for standalone operation.", errors)
    require(bool(re.search(r'\.uikit\s*=\s*false', system)),
            "iOS 15 must not request the iOS 16 UIKit hook library.", errors)
    require(bool(re.search(r'\.packs\s*=\s*false', system)),
            "iOS 15 must not request the parameter-pack runtime hook.", errors)

    parts = read("tweak/ios15/parts.py")
    expected = {
        "EncoreApps16.dylib",
        "libswiftObservation.dylib",
        "libswiftSynchronization.dylib",
        "libswift_errno.dylib",
        "libswift_stdio.dylib",
        "libswift_signal.dylib",
        "ImagePlayground",
        "ContactProvider",
    }
    declared = set(re.findall(r"['\"]([^'\"]+)['\"]\s*:", parts))
    missing = sorted(expected - declared)
    require(not missing, "iOS 15 compatibility bundle omits: " + ", ".join(missing), errors)

    main = read("tweak/patcher/main.mm")
    require("static Signing plainSigning" in main and
            all(name in main for name in (
                "platform-application", "get-task-allow",
                "run-unsigned-code", "com.apple.private.skip-library-validation")),
            "Standalone signing does not explicitly strip jailbreak-only entitlements.", errors)
    require("const ELSystem *here = ELSystemHere(); const bool packs = here && here->packs;" in main,
            "Standalone export does not derive runtime redirection from the selected host.", errors)
    require("if (packs) c.data = encore_redirect_runtime(std::move(c.data), false);" in main,
            "Standalone export runtime redirection is not gated by the host's packs flag.", errors)
    require("kSystem->uikit ? kUIKit : nil" in main,
            "Standalone export does not gate EncoreUIKit16 on the host capability.", errors)

    standalone = read("tweak/tests/standalone.py")
    require("LC_BUILD_VERSION" in standalone and "LC_VERSION_MIN_IPHONEOS" in standalone,
            "Standalone test does not verify Mach-O deployment targets against the iOS host.", errors)
    for marker, description in (
        ("--system", "the host selector"),
        ("build/ios15/19G71/compat/EncoreApps16.dylib", "the iOS 15 compatibility dylib"),
        ("build/ios15/19G71/tbds", "the iOS 15 linker declarations"),
        ("JAILBREAK_PATHS", "jailbreak-only load-path checks"),
        ("no valid signature", "embedded library signature checks"),
        ("signed with entitlements only a jailbreak has", "jailbreak entitlement checks"),
    ):
        require(marker in standalone, "Standalone test is missing " + description + ".", errors)

    if errors:
        print("iOS 15 standalone export source audit: FAILED")
        for error in errors:
            print(" - " + error)
        return 1
    print("iOS 15 standalone export source audit: PASS")
    print("Baseline: Encore Lite 0.6.8")
    print("Compatibility images checked in source: " + ", ".join(sorted(expected)))
    print("Note: this is not a build or a device runtime test.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
