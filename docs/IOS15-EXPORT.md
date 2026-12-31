# iOS 15 standalone IPA export

This branch adds the iOS 15 export capability to the shared Encore Lite exporter.

## Scope

- Base source: official Encore Lite 0.6.8 (`tweak/package/control`).
- Target: iOS 15.0–15.8, using the existing iOS 15 compatibility set under `usr/lib/encore-lite/15`.
- Output: a self-contained IPA intended for TrollStore installation and execution without a jailbreak.
- Project isolation: no Gemini- or ChatGPT-specific code or workflow changes.

## Implementation constraints

The existing exporter already embeds the compatibility libraries selected by the running `ELSystem`, lowers each app and extension's `MinimumOSVersion` to the host version, removes App Store signatures, and signs the rewritten files without jailbreak-only entitlements. On iOS 15, `uikit` and `packs` are false, and `tweak/ios15/parts.py` supplies EncoreApps16 plus its seven companion libraries.

The iOS 15 capability gate was previously disabled. This branch enables `ELCapExport` and updates the host-selection test to expect that gate.

## Required validation before calling this complete

1. Build the iOS 15 compatibility libraries and host patcher from the 0.6.8 source.
2. Export a decrypted app under the iOS 15 host fixture.
3. Inspect every Mach-O in the IPA: no encrypted slices, no unresolved Encore paths, all seven companion libraries present when referenced, and no jailbreak-only entitlements.
4. Verify app and extension `MinimumOSVersion` values are lowered to the actual iOS 15 host version and preserve the original requirement in `EncoreMinimumOSVersion`.
5. Install with TrollStore and launch on a non-jailbroken iOS 15 device. A successful build or static inspection alone is not a runtime pass.

No full GitHub Actions build is started by this change.