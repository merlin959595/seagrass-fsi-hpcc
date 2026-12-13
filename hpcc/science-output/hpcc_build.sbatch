#!/bin/bash
set -euo pipefail
export LC_ALL=C
q=$1
bundle=$2
test -d "$q" && test -d "$bundle"
out="$q/build-$SLURM_JOB_ID"
mkdir "$out"
printf 'BUILD_START %s\n' "$(date -Is)"
df -B1 --output=used,avail,iused,iavail,target "$HOME" "/data/icto/$USER"
sif="$HOME/seagrass-fsi-ompi507-scotch-time.sif"
test -s "$sif"
singularity exec --cleanenv "$sif" /bin/bash "$bundle/hpcc_build_in_container.sh" "$bundle" "$out"
test -s "$out/lib/libpreciceAdapterFunctionObject.so"
printf 'BUILD_COMPLETE %s\n' "$(date -Is)"
