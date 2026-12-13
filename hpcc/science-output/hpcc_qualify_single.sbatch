#!/bin/bash
set -euo pipefail
bundle=$1
lib=$2
r=/data/icto/$USER/seagrass-fsi558-runs.sNIpi9
recipe=$r/production-space-resume-24075.VLvCxC/three-day.py
marker=$r/production-space-resume-24075.VLvCxC/stage-36-pass.json
materials=$3
test -s "$recipe" && test -s "$marker" && test -s "$materials/blade.inp" && test -s "$lib"
printf 'QUALIFICATION_START %s\n' "$(date -Is)"
df -B1 --output=used,avail,iused,iavail,target "$HOME" "/data/icto/$USER"
export SINGULARITYENV_SLURM_JOB_ID="$SLURM_JOB_ID"
singularity exec --cleanenv -B /data/icto:/data/icto:ro "$HOME/seagrass-fsi-ompi507-scotch-time.sif" \
    /bin/bash "$r/repair-96764-github-20261122-v3/code-v5/run-96764-container.sh" \
    "$bundle/qualify_native_single.py" "$recipe" "$marker" "$materials" "$lib"
df -B1 --output=used,avail,iused,iavail,target "$HOME" "/data/icto/$USER"
printf 'QUALIFICATION_END %s\n' "$(date -Is)"
