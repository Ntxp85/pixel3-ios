#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
src=${FLAME_WIFI_SRC:?Set FLAME_WIFI_SRC to ios-flame/phone/wifi}
out=${WLAND_OUT:-"$root/work/driver-build/wland"}
case "$out" in
	/*) ;;
	*) out="$root/$out" ;;
esac
mkdir -p "$(dirname "$out")"
mkdir -p "$root/work/driver-build"
source_copy=$(mktemp -d "$root/work/driver-build/wland-src.XXXXXX")
trap 'rm -rf "$source_copy"' EXIT HUP INT TERM
cp -R "$src"/. "$source_copy"/
python3 - "$source_copy" <<'PY'
from pathlib import Path
import sys

for path in Path(sys.argv[1]).rglob("*"):
    if path.is_file() and path.suffix in {".c", ".h"}:
        content = path.read_bytes()
        if b"\r\n" in content:
            path.write_bytes(content.replace(b"\r\n", b"\n"))
PY
patch -d "$source_copy" -p1 --forward --batch < "$root/tools/blueline-wland.patch"

files="wland.c smem.c pmem.c glink.c link.c qmi.c rmtfs.c pdmapper.c tftp.c scm.c wlfw.c radio.c ipnet.c bridge.c"
case "$(uname -s)" in
	Darwin)
		cc=$(xcrun -f clang)
		sdk=$(xcrun --sdk iphoneos --show-sdk-path)
		(
			cd "$source_copy"
			"$cc" -arch arm64 -isysroot "$sdk" -miphoneos-version-min=16.0 \
				-O2 -Wall -Wextra -Wno-unused-parameter -Wl,-adhoc_codesign -o "$out" $files
		)
		codesign -f -s - "$out"
		codesign --verify --strict "$out"
		;;
	Linux)
		sdk=${IOS_SDKROOT:?Set IOS_SDKROOT to an iPhoneOS SDK}
		cc=${CLANG:-clang}
		ld64=${LD64_LLD:-$(command -v ld64.lld || true)}
		[ -n "$ld64" ] || { echo "ld64.lld is required on Linux" >&2; exit 1; }
		sdk_version=${IOS_SDK_VERSION:-$(basename "$sdk" | sed -E 's/^iPhoneOS([0-9.]+)\.sdk$/\1/')}
		(
			cd "$source_copy"
			"$cc" -target arm64-apple-ios16.0 -isysroot "$sdk" \
				--ld-path="$ld64" -Wl,-arch,arm64 -Wl,-platform_version,ios,16.0,"$sdk_version" \
				-Wl,-adhoc_codesign -O2 -Wall -Wextra -Wno-unused-parameter -o "$out" $files
		)
		;;
	*)
		echo "build-wland.sh supports macOS and Linux/WSL" >&2
		exit 1
		;;
esac

test -s "$out"
printf 'Built arm64 iOS Wi-Fi daemon: %s\n' "$out"
