#!/bin/bash
set -eo pipefail
bundle=$1
out=$2
export WM_MPLIB=SYSTEMOPENMPI
set +eu
source /usr/lib/openfoam/openfoam2512/etc/bashrc
source_rc=$?
set -e
test "$source_rc" = 0
export PATH="/opt/precice-3.4.1-ompi5/bin:/opt/openmpi-5.0.7/bin:$PATH"
export LD_LIBRARY_PATH="/opt/scotch-compat/lib:/opt/precice-3.4.1-ompi5/lib:/opt/precice-3.4.1-ompi5/lib64:/opt/openmpi-5.0.7/lib:/opt/openmpi-5.0.7/lib64:${LD_LIBRARY_PATH:-}"
export PKG_CONFIG_PATH="/opt/precice-3.4.1-ompi5/lib/pkgconfig:/opt/precice-3.4.1-ompi5/lib64/pkgconfig:${PKG_CONFIG_PATH:-}"
export PYTHONDONTWRITEBYTECODE=1
test "$WM_PROJECT_VERSION" = v2512
test "$(command -v mpirun)" = /opt/openmpi-5.0.7/bin/mpirun
source_adapter=/opt/openfoam-adapter-1.4.0
test -s "$source_adapter/Adapter.C"
find "$source_adapter" -maxdepth 2 -type f \( -name '*.C' -o -name '*.H' -o -name options -o -name files \) -not -path '*/lnInclude/*' -print0 | sort -z | xargs -0 sha256sum > "$out/pinned-adapter-source.sha256"
python3 -B "$bundle/native/stage_fluid_adapter.py" "$source_adapter" "$out/adapter"
mkdir "$out/lib"
cd "$out/adapter"
export PRECICE_OPENFOAM_TARGET_DIR="$out/lib"
export WM_NCOMPPROCS=4
./Allwmake > "$out/build.log" 2>&1 || { tail -60 "$out/build.log"; exit 1; }
sha256sum "$out/lib/libpreciceAdapterFunctionObject.so"
ldd -r "$out/lib/libpreciceAdapterFunctionObject.so" > "$out/ldd.log"
if grep -Eq 'not found|undefined symbol' "$out/ldd.log"; then
    cat "$out/ldd.log"
    exit 1
fi
find /opt -maxdepth 5 -type f \( -name nonlingeo_precice.c -o -name ccx_2.20.c \) -print
