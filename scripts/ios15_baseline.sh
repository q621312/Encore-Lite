#!/bin/bash
# Extract dyld declarations from the iPhone X restore images on macOS.
# 19G71 supplies the iOS 15.6 host declarations; 20H19 supplies iOS 16
# declarations needed to determine which symbols the iOS 15 adapter must add.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
mount="$work/system"
mounted=0
cleanup() {
    if [[ "$mounted" == 1 ]]; then
        hdiutil detach "$mount" >/dev/null || true
    fi
    rm -rf "$work"
}
trap cleanup EXIT
case "${1:-19G71}" in
19G71)
build=19G71
components=OS
out=build/ios15/19G71/tbds
digest=f0fa6786f161cce1ae18388c2e54d8c8491d5c752a834dd32552bface50700f3
url='https://updates.cdn-apple.com/2022SummerFCS/fullrestores/012-41672/846D04AF-17E5-4EE5-97D5-143CF58C74DB/iPhone10,3,iPhone10,6_15.6_19G71_Restore.ipsw'
;;
20H19)
build=20H19
components=Cryptex1,SystemOS
out=build/sdk131/ios16_tbds
digest=2517062048f0f6a39ee583271e5f2f2cb5e4c40c7cb32bf2e92909e727bb984b
url='https://updates.cdn-apple.com/2023FallFCS/fullrestores/042-55954/2E3BA2A8-D348-4DBD-97D2-D06AE513AAC0/iPhone10,3,iPhone10,6_16.7_20H19_Restore.ipsw'
;;
*) echo "Expected 19G71 or 20H19 (15.0 declarations: use ipsw download ipsw --device iPhone8,1 --build 19A346 --dyld, then build_ios16_tbds.py --cache ... --out build/ios15/19A346/tbds)" >&2; exit 2 ;;
esac
curl --fail --location --retry 3 --silent --show-error "$url" -o "$work/os.ipsw"
echo "$digest  $work/os.ipsw" | shasum -a 256 -c -
python3 - "$work" "$build" "$components" <<'PY'
import pathlib, plistlib, shutil, sys, zipfile
work = pathlib.Path(sys.argv[1])
build = sys.argv[2]
components = sys.argv[3].split(',')
with zipfile.ZipFile(work / 'os.ipsw') as archive:
    manifest = plistlib.loads(archive.read('BuildManifest.plist'))
    if manifest['ProductBuildVersion'] != build:
        raise ValueError('Unexpected restore build: ' + manifest['ProductBuildVersion'])
    for component in components:
        paths = {identity['Manifest'][component]['Info']['Path']
                 for identity in manifest['BuildIdentities']
                 if component in identity.get('Manifest', {})
                 and identity['Manifest'][component].get('Info', {}).get('Path')}
        if len(paths) != 1:
            raise ValueError(f'Expected one {component} image, found {len(paths)}')
        path = paths.pop()
        destination = work / (component + '.dmg')
        with archive.open(path) as src, destination.open('wb') as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
PY
rm "$work/os.ipsw"
mkdir -p "$mount"
found=0
IFS=,
for component in $components; do
    image="$work/$component.dmg"
    [[ -f "$image" ]] || continue
    if ! hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$image" >/dev/null; then
        continue
    fi
    mounted=1
    cache="$(find "$mount" -type f \\( -name dyld_shared_cache_arm64 -o -name dyld_shared_cache_arm64e \\) ! -path '*/DriverKit/*' -print | sort | head -n 1)"
    if [[ -n "$cache" ]]; then
        if [[ "$build" == "19G71" ]]; then
            python3 scripts/build_ios15_tbds.py --cache "$cache" --out "$work/tbds"
        else
            python3 scripts/build_ios16_tbds.py --cache "$cache" --out "$work/tbds"
        fi
        found=1
    fi
    hdiutil detach "$mount" >/dev/null
    mounted=0
    [[ "$found" == 1 ]] && break
done
unset IFS
if [[ "$found" != 1 ]]; then
    echo "No dyld_shared_cache_arm64 found in the selected restore components: $components" >&2
    exit 1
fi
for lib in UIKit Foundation SwiftUI libswiftCore.dylib libswiftFoundation.dylib; do
    test -s "$work/tbds/$lib.tbd"
    wc -c "$work/tbds/$lib.tbd"
done
mkdir -p "$out"
cp "$work/tbds/"*.tbd "$out/"
