#!/bin/bash
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=00:25:00

set -eo pipefail
if [[ $1 == inside ]]; then
    base=$2
    set --
    export WM_MPLIB=SYSTEMOPENMPI
    set +e
    source /usr/lib/openfoam/openfoam2512/etc/bashrc
    foam_rc=$?
    set -e
    (( foam_rc == 0 )) || exit "$foam_rc"
    export PATH=/opt/precice-3.4.1-ompi5/bin:/opt/openmpi-5.0.7/bin:$PATH
    export LD_LIBRARY_PATH=/opt/scotch-compat/lib:/opt/precice-3.4.1-ompi5/lib:/opt/precice-3.4.1-ompi5/lib64:/opt/openmpi-5.0.7/lib:/opt/openmpi-5.0.7/lib64:${LD_LIBRARY_PATH:-}
    cd "$base"
    sha256sum --quiet -c mesh-input.sha256
    args=(mpirun -np 4 --bind-to none checkMesh -parallel -noFunctionObjects -fileHandler uncollated
          -latestTime -allGeometry -allTopology -meshQuality -writeSets vtk)
    printf '%q ' "${args[@]}" > native-command.txt
    printf '\n' >> native-command.txt
    rc=0
    "${args[@]}" > log.checkMesh 2>&1 || rc=$?
    printf '%s\n' "$rc" > checkMesh.exit
    grep -E 'Time =|Mesh non-orthogonality|tet quality|Writing|Failed|Mesh OK' log.checkMesh || true
    exit "$rc"
fi

base=$1
src=$2
frame=$3
module load gnu14/14.2.0 openmpi5/5.0.7
image="$HOME/seagrass-fsi-ompi507-scotch-time.sif"
test -r "$image"
cd "$base"
cp -a "$src/system" system
for rank in 0 1 2 3; do
    p="processor$rank"
    mkdir -p "$p/constant" "$p/$frame"
    test -s "$src/$p/$frame/polyMesh/points"
    cp -a "$src/$p/constant/polyMesh" "$p/constant/"
    cp -a "$src/$p/$frame/polyMesh" "$p/$frame/"
    cmp --silent "$src/$p/$frame/polyMesh/points" "$p/$frame/polyMesh/points"
done
find system processor? -type f -print0 | sort -z | xargs -0 sha256sum > mesh-input.sha256
exec singularity exec --cleanenv -B /data/icto:/data/icto "$image" \
    /bin/bash "$base/diagnose_replay.sbatch" inside "$base"
