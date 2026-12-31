# iOS 15 standalone IPA export

This branch adds the iOS 15 export capability to the shared Encore Lite exporter.

## Scope

- Base source: official Encore Lite 0.6.8 (`tweak/package/control`).
- Target: iOS 15.0–15.8, using the existing iOS 15 compatibility set under `usr/lib/encore-lite/15`.
- Output: a self-contained IPA intended for TrollStore installation and execution without a jailbreak.
- Project isolation: no Gemini- or ChatGPT-specific code or workflow changes.

## Implementation constraints

The existing exporter already embeds the compatibility libraries selected by the running `ELSystem`, lowers each app and extension's `MinimumOSVersion` to the host version, removes App Store signatures, and signs the rewritten files without jailbreak-only entitlements. On iOS 15, `uikit` and `packs` are false, and `tweak/ios15/parts.py` supplies EncoreApps16 plus its seven companion libraries.

The iOS 15 capability gate was previously disabled. This branch enables `ELCapExport`, updates the host-selection test, and adds `tweak/tests/standalone.py --system 15` so the standalone exporter can be checked against the iOS 15 library set and host-version fixture. The test-only `standalone` command now uses the selected host version rather than assuming either iOS 16.7 or iOS 17.0.

## Reproducing the first iOS 15 library and fixture build

On a macOS host with Xcode command-line tools and Homebrew:

```sh
brew install opus
brew install blacktop/tap/ipsw
bash scripts/ios15_baseline.sh 19G71
bash scripts/ios15_baseline.sh 20H19
python3 scripts/build_lite.py --ios15 --prepared --check-inputs
python3 scripts/build_lite.py --ios15 --prepared
python3 scripts/build_compat_fixture.py --check-inputs
python3 scripts/build_compat_fixture.py
```

The iOS 15.6 step uses `ipsw` to read the split iOS 15 dyld cache and extract the required Mach-O images, then uses Xcode TAPI to create linker stubs. This avoids using the repository's iOS 27-specific dyld parser against the older iOS 15 cache format. The iOS 16 provider step creates the declarations used to decide which symbols the adapter must supply. Run each `--check-inputs` command before compiling: the library preflight checks declarations, source inputs, Opus, and Xcode tools; the fixture preflight checks the built dylib, linker declarations, fixture sources, and Apple tools. Neither preflight starts a build. `--prepared` is intentional: the extraction script has already generated those declarations, while the temporary dyld cache itself is not retained. The Opus dependency is resolved through `brew --prefix opus` (or `ENCORE_OPUS_PREFIX` when explicitly overridden), including on Intel Homebrew hosts.

The fixture is a focused typed-import/linkage test with a minimal app and the real iOS 15 compatibility dylib. It is not the complete Encore Lite package, does not prove that arbitrary decrypted apps export correctly, and does not replace the final TrollStore/non-jailbroken device test. The full tweak package also contains iOS 16/17 components and has additional build inputs; do not treat the iOS 15 library build as a complete package build.

## Required validation before calling this complete

1. Build the iOS 15 compatibility libraries and host patcher from the 0.6.8 source.
2. Export a decrypted app under the iOS 15 host fixture.
3. Inspect every Mach-O in the IPA: no encrypted slices, no unresolved Encore paths, all seven companion libraries present when referenced, and no jailbreak-only entitlements.
4. Verify app and extension `MinimumOSVersion` values are lowered to the actual iOS 15 host version and preserve the original requirement in `EncoreMinimumOSVersion`.
5. Verify every exported Mach-O's `LC_BUILD_VERSION` / legacy iOS deployment target is no newer than the host, in addition to checking every app and extension `MinimumOSVersion`.
6. Install with TrollStore and launch on a non-jailbroken iOS 15 device. A successful build or static inspection alone is not a runtime pass.

No full GitHub Actions build is started by this change.
## Source-level CI

Run the manual GitHub Actions workflow **iOS 15 export source checks** on this branch to check the 0.6.8 baseline, iOS 15 capability flags, companion-library manifest, jailbreak-entitlement stripping, and host-selection test. This workflow intentionally does not compile the compatibility dylib or create an IPA; it is a fast source gate before the longer build and runtime validation.
