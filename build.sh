#!/bin/sh
# Build the DECtalk provider for Bread OS readers.
#
#   sh build.sh DECTALK_SRC [OUT]
#
# DECTALK_SRC is a tree of dectalk/DECtalkMini (the recipe pins the commit).
# OUT defaults to ./dist and receives:
#   provider        static Cortex-A5 hard-float ARM executable, for the reader
#   provider-host   the same program for this machine, used by the tests
#   host/, arm/     objects, libdtc.a, provider.map and compiler.log per target
#
# Needs Debian gcc and arm-linux-gnueabihf-gcc 14. HOST_CC, HOST_AR, ARM_CC,
# ARM_AR and ARM_STRIP may name equivalent tools.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
src=$(cd "${1:?usage: sh build.sh DECTALK_SRC [OUT]}" && pwd)
mkdir -p "${2:-$here/dist}"
out=$(cd "${2:-$here/dist}" && pwd)

# cm_copt.c embeds __DATE__ and __TIME__; this is the upstream commit time.
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1790652108
cd "$here"

build_one() {
    target=$1 compiler=$2 archiver=$3 output=$4
    shift 4
    folder=$out/$target
    rm -rf "$folder"
    mkdir -p "$folder"
    common="-std=gnu11 -O2 -fno-strict-aliasing -fwrapv -fcommon
        -ffunction-sections -fdata-sections
        -ffile-prefix-map=$here=. -ffile-prefix-map=$src=upstream
        -Wno-error=implicit-function-declaration -Wno-error=incompatible-pointer-types -Wno-error=int-conversion
        -I$src/include -D_REENTRANT -DNOMME -DLTSSIM -DTTSSIM -DANSI
        -DBLD_DECTALK_DLL -DENGLISH -DENGLISH_US -DACCESS32 -DTYPING_MODE
        -DACNA -DDISABLE_AUDIO -DSINGLE_THREADED -DLIKE_43_OR_44
        -DNO_FILESYSTEM -DNO_CHARSET -DDT_EXTERN="
    : > "$folder/compiler.log"
    objects=
    for source in "$src"/src/*.c; do
        name=${source##*/}
        object=$folder/${name%.c}.o
        "$compiler" $common "$@" -frandom-seed="upstream/src/$name" -c "$source" -o "$object" 2>>"$folder/compiler.log" || {
            tail -80 "$folder/compiler.log" >&2
            return 1
        }
        objects="$objects $object"
    done
    "$compiler" -std=c11 -O2 -Wall -Wextra -Werror -I"$src/include" "$@" \
        -ffile-prefix-map="$here"=. -frandom-seed=provider.c -c provider.c -o "$folder/provider.o"
    "$archiver" rcsD "$folder/libdtc.a" $objects
    "$compiler" "$@" -Wl,--gc-sections,--build-id=none,-Map,"$folder/provider.map" \
        "$folder/provider.o" "$folder/libdtc.a" -lm -o "$output"
    echo "Built $output ($compiler)"
}

build_one host "${HOST_CC:-gcc}" "${HOST_AR:-ar}" "$out/provider-host"

build_one arm "${ARM_CC:-arm-linux-gnueabihf-gcc}" "${ARM_AR:-arm-linux-gnueabihf-ar}" "$out/provider" \
    -static -mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=hard -fno-tree-vectorize
"${ARM_STRIP:-arm-linux-gnueabihf-strip}" --strip-all "$out/provider"
