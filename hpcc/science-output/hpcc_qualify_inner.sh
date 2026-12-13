#!/bin/bash
set -uo pipefail
bundle=$1
recipe=$2
marker=$3
materials=$4
library=$5
unset BASH_ENV ENV
set +eu
export WM_MPLIB=SYSTEMOPENMPI
load_openfoam() { source /usr/lib/openfoam/openfoam2512/etc/bashrc; }
load_openfoam
rc=$?
set -eu
test "$rc" = 0
export PATH="/opt/precice-3.4.1-ompi5/bin:/opt/openmpi-5.0.7/bin:$PATH"
export LD_LIBRARY_PATH="/opt/scotch-compat/lib:/opt/precice-3.4.1-ompi5/lib:/opt/precice-3.4.1-ompi5/lib64:/opt/openmpi-5.0.7/lib:/opt/openmpi-5.0.7/lib64:${LD_LIBRARY_PATH:-}"
root="$HOME/hpcc-fsi/seagrass-implicit-20261111"
export LD_LIBRARY_PATH="$root/scripts/native/lib:$root/fsi-explicit-test/mesh-guard/lib:$LD_LIBRARY_PATH"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
test "$WM_PROJECT_VERSION" = v2512
test "$(command -v mpirun)" = /opt/openmpi-5.0.7/bin/mpirun
exec /usr/bin/python3 "$bundle/qualify_native_single.py" "$recipe" "$marker" "$materials" "$library"
