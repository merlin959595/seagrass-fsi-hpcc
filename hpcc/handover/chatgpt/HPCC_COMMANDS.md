# UM HPCC 操作命令

以下命令在已登录的 UM HPCC Bash 中执行。脚本只读监控无需节点分配，重算、全量哈希和压缩大目录按 HPCC 资源规则在计算节点运行。示例中的 `$HOME`、`$USER` 自动展开为当前账号。

## 一次查询全部 14 项

~~~bash
bash "$HOME/hpcc-chatgpt-handover-20261207/HPCC_STATUS.sh"
~~~

如果 HPCC Home 中没有脚本，从发布并实跑的固定版本下载。结果指纹应为 `459340384f1c35e6a91235ac44fd638d1a188296521949bfa6864ddd65d10d8f`。此块只写交接目录内一个新文件，保留已有版本。

~~~bash
(
  set -euo pipefail
  d="$HOME/hpcc-chatgpt-handover-20261207"
  mkdir -p "$d"
  f=$(mktemp "$d/.download.XXXXXX")
  curl -fsSL --retry 2 --max-time 35 \
    'https://raw.githubusercontent.com/merlin959595/seagrass-fsi-hpcc/fc57c51d55da2814bdbed3a8505e4ec6284c277f/hpcc/handover/chatgpt/HPCC_STATUS.sh' -o "$f"
  printf '%s  %s\n' 459340384f1c35e6a91235ac44fd638d1a188296521949bfa6864ddd65d10d8f "$f" | sha256sum -c -
  bash -n "$f"
  if [[ -e "$d/HPCC_STATUS.sh" ]]; then
    cmp "$f" "$d/HPCC_STATUS.sh"
    printf 'Existing installed script verified. Download is at %s\n' "$f"
  else
    mv -n -- "$f" "$d/HPCC_STATUS.sh"
  fi
  bash "$d/HPCC_STATUS.sh"
)
~~~

| 项目 | 一键输出位置及判断 |
|---|---|
| 1. 当前 Slurm | `SLURM / ALL ACCOUNT JOBS`，核对 WorkDir、JobName、JobState、Dependency、BatchHost、AllocTRES |
| 2. 全部相关作业 | 同段完整 `squeue -u "$USER"`，用 WorkDir 区分主线、接力和独立作业 |
| 3. 最新已收敛 | `OBSERVED_COMMON_CONVERGENCE` 来自两端 iterations 同窗 `Convergence=1`。表格未刷新时，`OBSERVED_BOTH_ADVANCED` 表示双方进入更晚窗口，前窗接受下界 |
| 4. 两端状态 | `LIVE ACCEPTANCE` 中流体物理 `Time =`、结构 `advance`、原生出错、日志修改时间。首窗可能多轮 |
| 5. preCICE 迭代和残差 | `relative_window/iterations`、`in advance: it … time-window … t …`、Solid `relative two-norm diff` 的 Force/DisplacementDelta。表头、字段含义下文 |
| 6. 叶尖与振荡 | 完整点的 `*-tip.csv` 与下文 `*-tip.json`。原生 watchpoint 增量是独立量，不读成绝对 NTIP 位移 |
| 7. Co | `Courant Number` 和 `Mesh Courant Number` 按最近一次输出查看，段内峰值用下文 awk |
| 8. 网格质量 | `SEAGRASS_MESH_GUARD` 实时计数和 `SAVED ACCEPTED CHECKPOINT` 末态数值。有效质量值随同对应时间 |
| 9. 内存 | `sstat` MaxRSS/AveCPU 及节点 `RealMemory/FreeMem`。历史通过 `sacct` 逐步查询，失败原因在下文 |
| 10. 存储与 inode | `SPACE / QUOTA / INODES`，HOME 和 Data ICTO 分开。`df -i` 是挂载层，`quota` 可能无账号细项 |
| 11. 续算点 | `VERIFIED_COMPLETE_CHECKPOINT` 的 marker、路径和结果。选该点前再核对相关哈希和同步 |
| 12. 维护 | `MAINTENANCE / VERIFIED EVIDENCE` 的归档、迁移、备份证据。耐久完整性用下文深查 |
| 13. 推进/停滞/失败 | 两次快照比较作业状态、最新接受窗、当前迭代、日志 mtime。区分排队、准备、首窗迭代和终止 |
| 14. 停止标准 | `TWO_CYCLES_CANDIDATE.json`、完整时序双阈值确认，参阅交接首页 |

脚本从实际运行作业的 WorkDir、已核实的两个控制器和正式接力命名空间定位记录。未来若更换为新命名空间且作业已退出，直接按新的真实控制器检查 `stage-*-pass.json`。脚本读取有界窗口日志、快速文件和检查点一致性；退出 0 表示快照采集成功，需要读报告内各项 `exit=`、磁盘、时间和失败标记。

## 分项追查

### 队列、计算节点内存和两参与方

~~~bash
squeue -u "$USER" -o '%.12i %.24j %.14T %.12M %.12l %R'
JID=$(squeue -h -u "$USER" -t RUNNING -o '%i|%j' | awk -F '|' '$2=="fsi-single-resume"||$2=="fsi-single-relay"{print $1}')
if [[ "$JID" =~ ^[0-9]+$ ]]; then
  scontrol show job "$JID"
  sstat -a -j "$JID" -o JobID,AveCPU,MaxRSS,MaxVMSize,AveDiskRead,AveDiskWrite
  node=$(squeue -h -j "$JID" -o '%N')
  [[ -n "$node" ]] && scontrol show node "$node" | grep -E 'NodeName=|RealMemory=|AllocMem=|FreeMem='
  timeout 8 sacct -j "$JID" -o JobID,JobName,State,ExitCode,Elapsed,ReqMem,MaxRSS,NodeList
else
  printf '未找到唯一运行中的正式主线，先根据上面的队列确认。\n'
fi
~~~

跑在计算节点里的 `sstat` 通过 Slurm 远程采样即可。`sacct` 的数据库出错时保留状态，查作业控制器 `run-<ID>.err` 和求解器原生输出。不要用登录节点 `free -h` 代指计算节点。

### 已验收时间、活跃日志、残差和质量

~~~bash
(
  set -euo pipefail
  root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
  ctl="$root/production-space-resume-21975.rnvP2U"
  jid=$(squeue -h -u "$USER" -t RUNNING -o '%i|%j' | awk -F '|' '$2=="fsi-single-resume"||$2=="fsi-single-relay"{print $1}')
  [[ "$jid" =~ ^[0-9]+$ ]]
  ctl=$(scontrol show job -o "$jid" | sed -n 's/.* WorkDir=\([^ ]*\).*/\1/p')
  [[ "$ctl" == "$root/"* ]]
  shopt -s nullglob
  cases=( "$root"/trial-"$jid"-three-day-s[0-9]* )
  grep -E 'OVERNIGHT_SPACE|THREE_DAY_FSI_START|THREE_DAY_FSI_PASS|REPAIRED_MESH' "$ctl/run-$jid.out" | tail -14 || :
  (( ${#cases[@]} )) || { printf '正在准备生产段\n'; exit 0; }
  case_dir=$(printf '%s\n' "${cases[@]}" | sort -V | tail -1)
  run="$case_dir/runs/hpcc-implicit-002"
  for f in "$case_dir"/{fluid,solid}.log; do
    [[ -f "$f" ]] || continue
    stat -c '%y %s %n' "$f"
    grep -E ' in advance: it |relative two-norm diff|largest residual force|^Time = |SEAGRASS_MESH_GUARD' "$f" | tail -10 || :
  done
  for f in "$run"/fluid/precice-Fluid-iterations.log "$run"/solid/precice-Solid-iterations.log \
           "$run"/solid/precice-Solid-convergence.log; do
    [[ -f "$f" ]] || continue
    printf '\n%s\n' "$f"
    head -1 "$f"
    tail -4 "$f"
  done
  if [[ -f "$case_dir/fluid.log" ]]; then
    awk '/^Courant Number/{if ($NF>co) co=$NF} /^Mesh Courant Number/{if ($NF>mesh) mesh=$NF}
         END{printf "Recorded segment Co max=%g MeshCo max=%g\n",co,mesh}' "$case_dir/fluid.log"
  fi
  if [[ -f "$case_dir/native-final-checkMesh.log" ]]; then
    grep -Ei 'Max:|Max skewness|Min volume|Concave cell|faces with|Mesh OK' "$case_dir/native-final-checkMesh.log"
  fi
)
~~~

绝对物理时刻 = `THREE_DAY_FSI_START` 的起点 + preCICE 相对时刻。各方 `advance` 的 `t` 是当前窗口之前接受的会话累计时间，OpenFOAM `Time =` 可先写正在尝试的时间。最新已保存点来自 `stage-*-pass.json` 加原生校验。日志表单的 `TimeWindow TotalIterations Iterations Convergence` 依次为本会话窗号、累计迭代、该窗迭代、收敛标志。Solid convergence 文本按其表头解释 Force 和 Delta 的范数，结构 `largest residual force` 属于 CCX 牛顿迭代。`squeue` 为 RUNNING 且日志、迭代或窗号前进，即有工作发生。连续两次观察日志无推进，再排查 I/O、进程及墙钟；先与正常首窗耗时比较，别凭短时不刷新终止。

### 叶尖轨迹和停止判据

~~~bash
root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
control="$root/production-space-resume-21975.rnvP2U"
tip="$control/trial-110622-three-day-s12-tip"
head -1 "$tip.csv"
tail -6 "$tip.csv"
jq '{time_s,samples,latest_dx_m,extrema_0_02mm,extrema_0_10mm,two_cycles_candidate}' "$tip.json"
find "$root"/production-space-resume-* "$root"/production-space-relay.* -maxdepth 1 \
  \( -name 'TWO_CYCLES_CANDIDATE.json' -o -name 'RELAY_READY.json' \) -print
~~~

替换为实际快照中的最新控制器和 `<已验收段名>-tip`。NTIP 的 XYZ 列单位为 m，乘 1,000 为 mm。看峰谷及同相事件，报告采样范围、两门槛和可辨周期。`TWO_CYCLES_CANDIDATE.json` 出现后查实际内容及原生止算证据。

## 容量诊断和已验证归档

### 使用量、维护是否在运行及依赖

~~~bash
data="/data/icto/$USER"
root="$data/seagrass-fsi558-runs.sNIpi9"
maint="$HOME/HPCC-Probe-archive-20261207.yD6nhf"
df -hP "$HOME" "$data"
df -iP "$HOME" "$data"
timeout 8 quota -s
squeue -u "$USER" -o '%.12i %.26j %.14T %.12M %R'
timeout 8 systemctl --user list-timers --no-pager
grep -E 'START_FREE|COPY|RELEASED|ARCHIVE_VERIFIED' "$maint/archive-111311.out"
cat "$maint/moved.tsv" "$maint/home-released.txt"
find "$HOME"/hpcc-storage-clean* -maxdepth 1 -name COMPLETE -print
find "$HOME/HPCC-F-archive-20261206.U3h1kI" -maxdepth 1 -type f -name '*.part' -ls
jq -r '.status' "$data/hpcc-fsi-backups/long-job-91543-FULL-BACKUP-20261119/BACKUP_COMPLETE.json"
# 111313 之前的正式祖先清单，返回路径只用于查询。
python3 "$root/production-space-resume-21975.rnvP2U/three-day.py" 1 archives | tail -12
# 另查控制器中直接访问的资产，它们可能不在 archives 清单。
grep -nE 'verified_backup|tet-restart|mount|singularity' "$root/production-space-resume-21975.rnvP2U/three-day."{py,sbatch}
~~~

当前容量紧时，从旧存储清单 `$HOME/hpcc-storage-inventory-final-20261204.olw3EN/Data_ICTO-directories-and-top-level.txt` 和实际 `stat/du` 着手；全盘扫描避免在登录节点反复执行。初筛前保持两组其他任务的目录。示例的三份旧长窗在 Data ICTO 是链接，从链接删除或移除 Home raw 都会损失一条访问路径。归档失败查 `archive-*.err`、`.part`、返回码、来源写入是否仍在继续、Home 空间、`moved.tsv`。已迁出项目保留验证副本，不执行整个历史包脚本重试。

### 核验已生成的包并在新目录解压

以下针对实际的三份旧长窗压缩包。校验和解包有数 GiB 的 I/O，按需在分配的计算节点执行。第一段只读，第二段新建独立还原目录。不得用解包覆盖原路径。归档包含原来的软链接，项目引用仍需保留。

~~~bash
(
  set -euo pipefail
  cd "$HOME/HPCC-Probe-archive-20261207.yD6nhf"
  name=SingleBlade150mm_EarlyWindowProbes_108106_108142_108989.tar.gz
  sha256sum -c "$name.sha256"
  gzip -t "$name"
  tar -tzf "$name" | awk 'NR<=12 {print} END {print "archive entries:", NR}'
)
~~~

~~~bash
(
  set -euo pipefail
  cd "$HOME/HPCC-Probe-archive-20261207.yD6nhf"
  name=SingleBlade150mm_EarlyWindowProbes_108106_108142_108989.tar.gz
  [[ $(df -B1 --output=avail "$HOME" | tail -1) -gt 4000000000 ]]
  sha256sum -c "$name.sha256"
  restore=$(mktemp -d "$HOME/restore-window-probes.XXXXXX")
  tar --no-same-owner -xzf "$name" -C "$restore"
  for item in 108106 108142 108989; do
    name="trial-$item-window-probe"
    test -s "$restore/$name/STATE.json"
    diff=$(rsync -aHcni --delete -- "raw/$name/" "$restore/$name/")
    [[ -z "$diff" ]] || { printf '%s\n' "$diff"; exit 1; }
  done
  printf 'RESTORE_VERIFIED %s\n' "$restore"
)
~~~

以后手动续做独立归档，沿用 `rsync -aH`、干跑 `rsync -aHcni --delete`、`.part` → 校验 → 发布的顺序。发现 `.part` 或一份未校验副本时检查现有批作业与原目录，不把临时文件当作可恢复副本。只有逐项查清路径和依赖、原件静止、目标容量足够时才启动。传 F 后在 Windows 从归档清单比对 `Get-FileHash -Algorithm SHA256`，确认两端实际结果再考虑处理中转包。

## 跨作业接力与恢复

### 逐项验证同一检查点

这块对交接的最近完整点做现场复查。另一个时刻使用其正式 marker 及实际结果。检查点与完整数据的保护以当前生产脚本为准。

~~~bash
(
  set -euo pipefail
  root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
  marker="$root/production-space-resume-20775.wJe2qA/stage-12-pass.json"
  jq -e '.job==110622 and .time_s==2.1975 and .windows==80' "$marker"
  parent=$(jq -r '.path' "$marker")
  time_s=$(jq -r '.time_s' "$marker")
  run="$parent/runs/hpcc-implicit-002"
  jq '{status,accepted_time_s}' "$parent/STATE.json"
  jq '{status,final_time_s,accepted_windows,participant_exit_codes,read_restart_step}' "$parent/FSI_SEGMENT_RESULT.json"
  for rank in {0..7}; do
    stage="$run/fluid/processor$rank/$time_s"
    for name in U p phi pointDisplacement polyMesh/points uniform/time; do
      [[ -s "$stage/$name" || -s "$stage/$name.gz" ]]
    done
    printf 'FLUID_RESTART_PRESENT rank=%s time=%s\n' "$rank" "$time_s"
  done
  for f in "$run"/solid/{seagrass.rout,kinematic_state.bin} "$run/restart_reference/Solid-Mesh.coords"; do
    test -s "$f"
    stat -c '%s %y %n' "$f"
  done
  tail -2 "$run/fluid/precice-Fluid-iterations.log"
  tail -2 "$run/solid/precice-Solid-iterations.log"
  grep -E 'Time =|Mesh OK\.|Max skewness' "$parent/native-final-checkMesh.log"
  grep -E 'restartFromDeformed|DisplacementDelta' "$run/fluid/system/preciceDict"
  grep -E 'DisplacementDelta|initialize=|time-window-size' "$run/precice-config.xml"
  grep -Ei 'read-data|write-data' "$run/solid/config.yml"
  sha256sum "$run"/solid/{seagrass.rout,kinematic_state.bin}
)
~~~

保留运行平台的原始参考坐标和已有变形流体网格，结构使用同窗的 `.rout`、`kinematic_state.bin` 和实际 replay 的 `*RESTART, READ, STEP=N`。`FSI_SEGMENT_RESULT.json` 的 `read_restart_step` 是此段读取的父步骤，下一段使用末态真实验证获得的步骤，不能把该字段直接复用。生产私有副本构建器处理 `.rout → .rin` 和输入；保持原始坐标注册、`restartFromDeformed false`、Force-only 初始化及 Delta 增量。新 preCICE 会话重新累积 IQN 历史，求解器内单窗 rollback 与跨作业重新启动是两个环节。

### 复制静止的正式段作为备份

以下复制已验收的历史段到全新 Home 目录，保留原目录。用户确认空间并在分配的计算节点运行。比对的是该目录全部条目和内容。存在指向目录外的链接时，也要保护其目标；完整可独立恢复需要另存这些目标及一并核验祖先依赖、控制器和生产资源。`91543` 使用专门全量备份脚本及现有清单，不重复覆盖。

~~~bash
(
  set -euo pipefail
  data="/data/icto/$USER"
  root="$data/seagrass-fsi558-runs.sNIpi9"
  control="$root/production-space-resume-20775.wJe2qA"
  parent=$(jq -r '.path' "$control/stage-12-pass.json")
  [[ "$parent" == "$root/trial-110622-three-day-s12" ]]
  test "$(jq -r '.status' "$parent/STATE.json")" = FSI_LONG_SEGMENT_PASS
  # du -sb 为容量保守估计，下面不修改源目录。
  source_bytes=$(du -sb "$parent" | cut -f1)
  available=$(df -B1 --output=avail "$HOME" | tail -1)
  (( available > source_bytes + 1073741824 ))
  backup=$(mktemp -d "$HOME/formal-2197500-copy.XXXXXX")
  rsync -aH -- "$parent/" "$backup/stage/"
  rsync -a -- "$control/stage-12-pass.json" "$control/settings.json" "$control/three-day.py" "$control/three-day.sbatch" "$backup/"
  diff=$(rsync -aHcni --delete -- "$parent/" "$backup/stage/")
  [[ -z "$diff" ]] || { printf '%s\n' "$diff"; exit 1; }
  printf 'STAGE_COPY_VERIFIED %s\n' "$backup"
  # 在副本目录中为小型关键重启集合另外保存 SHA-256。
  (cd "$backup" && sha256sum stage/runs/hpcc-implicit-002/solid/{seagrass.rout,kinematic_state.bin} \
    stage/runs/hpcc-implicit-002/restart_reference/Solid-Mesh.coords > RESTART.sha256 && sha256sum -c RESTART.sha256)
)
~~~

验证已存在的 `91543` 备份时，读取封存 `BACKUP_COMPLETE.json`、`full-source-sha256-manifest.json` 及 Slurm 侧车，并使用生产冻结版本的 `verified_backup`。以下只读快速查完整回执及条目数。全量重验应在计算节点使用同一冻结版本，当前生产会自动调用。

~~~bash
data="/data/icto/$USER"
b="$data/hpcc-fsi-backups/long-job-91543-FULL-BACKUP-20261119"
jq '{status,original_job,file_and_directory_entries,source_file_bytes,manifest_SHA256}' "$b/BACKUP_COMPLETE.json"
jq 'length' "$b/full-source-sha256-manifest.json"
ls -ld "$b/long-job-91543" "$HOME/hpcc-fsi/three-day-proven/long-job-91543"
~~~

### 按已验证的方式起新的恢复作业

**只在已确认正式主线实际停止、没有可运行接力、已排除科学停止、已解决根因且用户决定提交后执行。当前 111313 正常运行时此命令应在防重检查退出。** 这是 111311 生成 111313 和 111314 所用控制器与 `sbatch` 接法的参数化版本。只允许 `HPCC_STATUS.sh` 找到的最新完整生产 marker。脚本本次未提交新的求解器进行测试。手工重试前还需确认没有其他用户会话同时执行提交。

~~~bash
(
  set -euo pipefail
  umask 077
  root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
  h="$HOME/hpcc-chatgpt-handover-20261207"
  exec 9>"$h/formal-submit.lock"
  flock -n 9 || { echo 'Another handover submit process holds the lock.'; exit 1; }
  queue=$(squeue -h -u "$USER" -o '%i|%j|%T|%r')
  printf '%s\n' "$queue"
  # 允许依赖已判死的旧 PENDING 记录继续留在队列，仅拒绝仍可能启动的同线作业。
  if awk -F '|' '$2~/^fsi-single-(resume|relay)$/ && !($3=="PENDING" && $4=="DependencyNeverSatisfied"){live=1}
                    END{exit !live}' <<<"$queue"; then
    echo 'STOP: formal job or a usable relay already exists.'
    exit 1
  fi
  snapshot=$(bash "$h/HPCC_STATUS.sh")
  if grep -Fq 'TWO_CYCLES_CANDIDATE.json:' <<<"$snapshot"; then
    echo 'STOP: inspect the scientific stop marker before submission.'
    exit 1
  fi
  marker=$(sed -n 's/^Marker: //p' <<<"$snapshot" | head -1)
  [[ "$marker" == "$root/"*/stage-*-pass.json && -s "$marker" ]]
  prev=$(dirname "$marker")
  stage=${marker##*/stage-}
  stage=${stage%-pass.json}
  [[ "$stage" =~ ^[0-9]+$ ]]
  job=$(jq -er '.job' "$marker")
  time_s=$(jq -er '.time_s' "$marker")
  parent=$(jq -er '.path' "$marker")
  [[ "$parent" == "$root/trial-$job-three-day-s$stage" && -s "$parent/STATE.json" ]]
  test "$(jq -er '.status' "$parent/STATE.json")" = FSI_LONG_SEGMENT_PASS
  [[ $(df -B1 --output=avail "$root" | tail -1) -gt 3200000000 ]]
  test -s "$prev/three-day.py" && test -s "$prev/three-day.sbatch"
  new=$(mktemp -d "$root/production-space-resume-manual.XXXXXX")
  cp -p "$prev"/three-day.{py,sbatch} "$new/"
  jq --arg prev "$prev" --argjson job "$job" --argjson stage "$stage" --argjson t "$time_s" \
    '.previous=$prev | .previous_job=$job | .recovery=$stage | .recovery_time_s=$t | .checkpoint_resume=true' \
    "$prev/settings.json" > "$new/settings.json"
  bash -n "$new/three-day.sbatch"
  python3 "$prev/three-day.py" "$((stage+1))" archives > "$new/expected-archives.txt"
  python3 "$new/three-day.py" 1 archives > "$new/verified-archives.txt"
  cmp "$new/expected-archives.txt" "$new/verified-archives.txt"
  echo "SUBMIT_FROM $job $time_s $parent -> $new"
  job_new=$(sbatch --parsable --chdir="$new" -J fsi-single-resume \
    -o "$new/run-%j.out" -e "$new/run-%j.err" "$new/three-day.sbatch" "$new")
  [[ "$job_new" =~ ^[0-9]+$ ]]
  printf '%s\n%s\n' "$job_new" "$new" | tee "$new/submitted-job.id"
  relay=$(mktemp -d "$root/production-space-relay.XXXXXX")
  cp -p "$new"/three-day.{py,sbatch} "$relay/"
  jq --arg prev "$new" --argjson job "$job_new" \
    '.previous=$prev | .previous_job=$job | .recovery=null | del(.recovery_time_s,.checkpoint_resume)' \
    "$new/settings.json" > "$relay/settings.json"
  bash -n "$relay/three-day.sbatch"
  job_relay=$(sbatch --parsable --dependency="afterok:$job_new" --chdir="$relay" -J fsi-single-relay \
    -o "$relay/run-%j.out" -e "$relay/run-%j.err" "$relay/three-day.sbatch" "$relay" "$new")
  [[ "$job_relay" =~ ^[0-9]+$ ]]
  printf '%s\n%s\n' "$job_relay" "$relay" | tee "$new/submitted-relay.id"
  squeue -j "$job_new,$job_relay" -o '%.12i %.25j %.14T %R'
  printf 'VERIFY: bash %q\n' "$h/HPCC_STATUS.sh"
)
~~~

若只提交新主作业成功但接力失败，先读新目录 `submitted-job.id`、已有队列和报错，补提交一次接力即可。需为健康主线排下一级时，使用同一块中 `relay` 之后的既有参数方式，并先检查已有 `afterok` 依赖，不重提主作业。取消已判死旧接力要先用 `scontrol show job <ID>` 和 `squeue` 核对状态与前驱，再由用户明确授权，仅取消这个旧 PENDING ID。

### 真正接续的验收

1. 新日志 `THREE_DAY_FSI_START <新ID> <旧通过物理时间> <新目标>` 一致；开跑后双方第一新窗接受，物理时间为旧时刻加 `0.000125 s`，OpenFOAM 日志未从 0 开始。
2. 逐窗对照 `precice-Solid-watchintegral-Interface-Integral.log` 的同一物理时间、已接受 Fx/Fy/Fz 或可用力矩。用表头辨认 Force；跨作业前后的初始化 Force 与上一窗对应值核对。`DisplacementDelta` 和绝对位移要分别对比。再查 `*-tip.csv`、流体位移及网格点、Co/MeshCo、迭代和残差。历史 G0–G3 有重叠区的 Fx/Delta 严格 1% 标准，G1 Fx 实际失败。向未来计算没有同一时刻不中断参考，记录首窗连续性和各保护，不虚构误差。
3. 整段接收 80 窗、双方退出 0、末态通过、最新可用点推进。如果 MaxRSS、Co 或网格质量临近限制，按 [故障手册](TROUBLESHOOTING.md) 处理。`afterok` 仍然依赖前驱实际成功退出。
