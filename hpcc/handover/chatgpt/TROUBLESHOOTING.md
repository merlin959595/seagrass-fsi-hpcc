# 历史故障与恢复

先运行 [一键检查](HPCC_COMMANDS.md#一次查询全部-14-项)。记录首个错误、双方最后共同接受时间、最新完整检查点和失败目录。先保留错误证据。终止、删除或修改前让用户明确受影响的作业和文件。以下各项的恢复入口是 [经验证的生产提交方式](HPCC_COMMANDS.md#按已验证的方式起新的恢复作业)，它仅允许从已完整的正式点启动。

## 确定失败点和原生错误

下面命令以交接时最新实际存储中断的作业 110622 为例，只需根据快照替换控制器、ID 和失败段。没有新段时，查看前驱的正式检查点和作业包装器；已通过段的日志不能解释相邻段的错误。

~~~bash
root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
ctl="$root/production-space-resume-20775.wJe2qA"
job=110622
squeue -h -j "$job" -o '%i|%j|%T|%M|%r'
timeout 8 sacct -j "$job" -o JobID,State,ExitCode,Elapsed,ReqMem,MaxRSS
find "$ctl" -maxdepth 1 \( -name 'stage-*-pass.json' -o -name 'RELAY_READY.json' \) -print | sort -V | tail -4
grep -nEi 'OVERNIGHT_SPACE|THREE_DAY_FSI|Traceback|out.of.memory|oom.kill|No space|Disk quota|Insufficient free space|Killed|DUE TO TIME LIMIT|MPI_ABORT|FOAM FATAL|not converg' \
  "$ctl/run-$job."{out,err} | tail -22
~~~

若有失败算例，下面是已知真实的历史坏面 103700。它演示如何定位角度、偏斜、凹单元、体积和首个保护失败；不触发求解。

~~~bash
root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
bad="$root/trial-103700-three-day-s6"
for f in "$bad"/{STATE.json,fluid.log,solid.log,native-final-checkMesh.log}; do
  [[ -f "$f" ]] || continue
  printf '\n%s\n' "$f"
  grep -nEi 'SEAGRASS_MESH_GUARD|Checking faces in error|meshQualityFaces|Min volume|negative|concave|skewness|non-orth|tetFailed|pyramid|FOAM FATAL|MPI_ABORT|relative two-norm diff|not converg' "$f" | tail -18 || :
done
q="$root/mesh-repair-121325.gPqO6T"
jq . "$q/QUALIFIED.json"
grep -Ei 'Max:|Max skewness|Min volume|Mesh OK' "$q/check-1.21325.log" | tail -9
~~~

## 快速决策表

| 故障 | 识别与主要原因 | 处理、已验证证据、验收与停止条件 |
|---|---|---|
| Slurm 墙钟超时 | `TIMEOUT` / `DUE TO TIME LIMIT`，或提交时只看到 `DependencyNeverSatisfied`。作业段长超过预留，或外部取消 | 查 `scontrol show job "$job"`、`sacct`、`RELAY_READY.json`。生产包装器正常主动停在段边界，写 `WALLTIME_CHECKPOINT_STOP` 并将前驱成功交给 `afterok`。硬超时后从最近 `stage-N-pass.json` 重新提交，丢弃未通过尾段。没有完整点或接力已实际运行时不重复提交 |
| Slurm `OUT_OF_MEMORY` | `slurmstepd`/`oom_kill`/`OUT_OF_MEMORY`、作业 cgroup，或单独的节点 OOM 事件；`Killed` 一行证据不足 | 运行 [节点、MaxRSS、历史记录命令](HPCC_COMMANDS.md#队列计算节点内存和两参与方)。若确认超过请求，在新的隔离控制目录中按实测增加 `--mem`，保持 8 MPI、CCX 4 线程和物理配置，得到真实获批的资源后从完整点重启。节点故障请管理员核实，不自行扩大 MPI 数。现场该主线中断有 Data ICTO 错误，未取得可归因 OOM 的生产作业复现，内存修改没有已验证结果。验收是新资源已分配、无 OOM 证据、80 窗及网格/重启通过 |
| Data ICTO / Home 存储不足 | `OVERNIGHT_SPACE`、`Insufficient free space for next stage and output`、`ENOSPC`、`Disk quota exceeded`；检查实际写入盘，不混用 inode 与容量 | 用 [容量与归档命令](HPCC_COMMANDS.md#容量诊断和已验证归档)。110622 后经 111311 把确认独立的三份旧长窗归档到 Home，逐文件对比，释放 1.94 GiB，111313 从 2.197500 s 启动。111312 只去除已在 F 盘验证的 Home 中转重复包。验收为 `df` 达门槛、日志显示启动通过、原目录和检查点可读。只剩唯一历史数据、依赖不明或目标盘容量不足时停止清理 |
| 清理或压缩程序失效 | 作业不在队列且缺 `ARCHIVE_VERIFIED`/`COMPLETE`，`.part` 遗留、gzip 错、干跑有差异、目标空间不足 | 读 `archive-111311.err`、`moved.tsv`、`home-released.txt` 与候选的真实作业日志。按手册逐个校验、先保留源和已验证副本，用全新临时位置重做失败项。已验证方法是 `rsync -aH` + 命令干比 + `gzip -t` + SHA-256；迁移已完成的项不重跑历史脚本。压缩校验或软链接不符时停止，恢复后内容及可重启路径应都可访问 |
| Co 或 MeshCo 超限 | `^Courant Number` / `^Mesh Courant Number` 的 max>0.5，或 `CO_GUARD`/原生超限。时间步加大、局部小网格/相对速度、ALE 变形 | 执行 [Co 的段内最大值查询](HPCC_COMMANDS.md#已验收时间活跃日志残差和质量)，查 maxCo、`adjustTimeStep`、网格和稳定来流。108106/108142/108989 是隔离长窗试算，保留失败证据。生产取最后真实完整点和已验证 0.000125 s 配置继续；超限若来自当前生产则先定位时空热点和首个因果。隐式 FSI/PIMPLE 能否稳定与工程保护阈值是两回事。0.00125 s、子循环或改 Co 阈值未经正式验收，不能直接替换。验收为 Co、MeshCo 过关及物理/质量一致 |
| 最大非正交角超限 | 严格细项 `non-orthogonality`、`qualityFailed`、坏面集合。一般质量输出可显示 OK，细项仍失败 | 103700 在 1.213250 s 有 65.068490°；从 1.207500 s 私有恢复，rank 5 face 9857 及邻域有界投影，保留边界/MPI 共享点，候选 `face9857-.437`，实际 103955 通过 1.217500 s 并继续。读上面的 `QUALIFIED.json`、原生对照与已修复末态。从新坏面按坐标定位，不复制旧面编号。几何重放、首窗、旧失败点及缓冲段逐项通过后恢复；过 65° 或反常首窗停止 |
| 最大偏斜度超限 | `Max skewness`、`faces with skewness > 4 (internal) or 20 (boundary)`、`skewFailed`。近根、粗细过渡、剪切集中 | 历史 96358 在 0.558250 s 偏斜 4.000079。分阶段平滑调整床面/叶片扩散分布后 96763 到 0.563500 s；99727 后增加 `bladeQualityMotion`，99989/99990 到 0.602500 s。按原生失败面和现有证据重放，新设置合格前保持原保护。验收为严格偏斜计数 0、其他指标同时通过、真实缓冲段接受 |
| 凹单元 | `Concave cell`、`concave=` 非零，或面凹性细项；形变使局部面平面相对位置翻转 | 96764 rank5 cell3535 在 0.579375 s，C2 转移到 cell2758。已测试的 2× 放大使首步更差；0.98 小修正让 98544 过至 0.581500 s。102364 的后续凹性另用 `mesh-convex-10575.7LZiKG/QUALIFIED.json` 定址。按下文私有回放流程，保留边界与分区，验收 concave=0 且其他指标及原生 FSI 通过。只转移失败点、出现新坏面时停止 |
| 负体积 | `Min volume` ≤0、负总体积/面锥、`illegal cell`、mesh guard 中止。也可能先从 tet/pyramid/inverted face 暴露 | 从最后严格守护通过且可重启的同步点恢复。在私有重放检查最小体积、面锥、分解 tet 与邻域，修正后再跨越失败点。已验证相关案例 100745 的分解 tet 阈值失败，校正后 100953 过 0.702500 s。未取得当前主线负体积故障的独立修复证据，不套用此案例为负体积 PASS。负值、NaN、四面体或面锥失败禁止续算 |
| preCICE 严格不收敛 | 同一 `time-window` 迭代达到上限，`Strict convergence measures` / `not converged`，Force 或 Delta 残差未低于 1e-5。首窗 IQN 重建较慢，长窗或失配也会发散 | 用 [残差命令](HPCC_COMMANDS.md#已验收时间活跃日志残差和质量) 核对实际窗、限值、网格、Co、两端时钟。111313 首窗在上限 100 的现行生产设置下用 40 次实际接受，未改变双阈值；历史大窗失败不能据此判可用。如果这是新失败，排除首发网格/温启动/结构错误后才从已验收点重试。达到上限、任一残差超门槛、两端接受不一致即停止 |
| CalculiX 失败 | `*ERROR`、`seagrass.sta` 的步/增量、`largest residual force`、`too many cutbacks` 或无法读取 restart；有时是流体先停造成的对端退出 | 读 [结构专查](#原生环境与结构专查)，对比真实步骤、原参考坐标、`.rout`、`kinematic_state.bin` 和冻结二进制；通过生产构建器生成私有 `.rin`。91543 增量协议及后续阶段验证了同步结构恢复，不证明任意求解器错误的修复。结构先失败或缺真实步骤时禁止造空状态。验收为真实重启步、结构进程 0、与流体共窗接受 |
| OpenFOAM 失败 | `FOAM FATAL ERROR`/`FATAL IO ERROR`、`SIGFPE`、`wrong token`，或网格 guard 最先失败 | 保存首个错误，逐分区查 8 份同一物理时刻、`pointDisplacement`、`polyMesh/points`、`uniform/time`、字典/库。已验证定址方法见非正交和凹性。I/O、错库、网格或数值故障走各自支路。验收原生流体退出 0、网格和两端末态通过。不要只启动单独流体改写生产点 |
| MPI 并行/通信 | `MPI_ABORT`、`ORTE/PMIx`、`libmpi.so`、`rank` 非零，先排除一个 rank 因网格或 I/O 失败引发的连带中止 | 用 [环境专查](#原生环境与结构专查) 核对生产 SIF 和 8 rank 命令；冻结 Open MPI 5.0.7 容器已在生产验证。若确为宿主 MPI/ABI 混用，恢复相同容器、路径和启动方式后从完整点恢复。不改变 rank 或用别的库碰试。双方退出及全域并行末态检查通过方可晋升 |
| 跨作业续算失真 | 首窗 ALE/力跳变、Fx 反号、MeshCo 大幅异常，或相同物理时刻尚未对齐。旧 absolute 位移重复施加，接口参考错位 | 91767/91819/91878 属于真实失败。已验证原始参考注册 + `restartFromDeformed false` + Force-only 初始数据 + `DisplacementDelta`，保留已变形 ALE/CCX 状态。G0/G2/G3 历史重叠参考通过，G1 Fx 1.025275% 保留 FAIL。按 [续算核查与真实接续验收](HPCC_COMMANDS.md#跨作业接力与恢复)，比较同物理时间已接受数据；异常跳变或只有单侧证据时停止 |
| 检查点缺失或哈希不符 | `No such file`、`Restart…`、清单和目录不同、字段/时间或引用软链接丢失 | 运行 [逐项验证同一检查点](HPCC_COMMANDS.md#逐项验证同一检查点)。经已校验副本在新位置恢复并核验实际引用，否则往回找前一个完整 marker。示例 111311 提交前按 SHA 校验两份结构文件并检查八分区。禁止合并不同物理时刻的单方检查点、手工空填或修改通过记录 |
| 耦合时间不同步 | 同一会话 Solid/Fluid 最后窗号不同，或相对钟被当作绝对时间，时钟停在 rollback | 将 `THREE_DAY_FSI_START` 中的源时刻加双方相对时间，由两端表或 advance 交叉验证。同一时刻八分区、CCX 与 preCICE 同时验证，从前一共同保存点接续。111313 已核对起点 2.197500 s 与首个接受点 2.197625 s。时间偏差、重启步骤或初始 Force 不明时停止 |
| ALE 大变形下质量下降 | 非正交/偏斜余量衰减、最小体积下降、MeshCo 跳变、坏面出现集中；扩散场改变可使首窗更差 | 记录所有细项和坏面坐标、MPI 分区、界面约束。优先沿已验证 `bladeQualityMotion` 与连续系数过渡做私有有界修正。`96764`、`100745`、`103700` 有不同的实际案例。先几何重放，再真实跨故障与缓冲段，比较位移、力、质量及守恒。连续过阈、网格折转或改动引起首窗失真时停。禁止强行放宽、改物理条件或在线编辑 |

## 原生环境与结构专查

~~~bash
root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
case_dir="$root/trial-110622-three-day-s12"
run="$case_dir/runs/hpcc-implicit-002"
sif="$HOME/seagrass-fsi-ompi507-scotch-time.sif"
ls -lh "$sif" "$run"/solid/{seagrass.rout,kinematic_state.bin}
cat "$case_dir/COMMANDS.json"
grep -m2 -E 'Version|This is preCICE|Using up to' "$case_dir/solid.log"
grep -nEi 'ERROR|restart|cutback|not converg|largest residual force' "$case_dir/solid.log" | tail -12
tail -6 "$run/solid/seagrass.sta"
grep -nEi 'FOAM FATAL|SIGFPE|MPI_ABORT|PMIx|SEAGRASS_MESH_GUARD' "$case_dir/fluid.log" | tail -12
~~~

## 网格修复的历史入口与验收顺序

只读提取已验证基线和候选证据。每种 ALE 失败的具体点、坐标、字段和系数须由这次失败定位。下面不会执行现有修复脚本，已经存在的已通过目录不作为新跑工作目录。

~~~bash
root="/data/icto/$USER/seagrass-fsi558-runs.sNIpi9"
q="$root/mesh-repair-121325.gPqO6T"
ls -l "$q"/{QUALIFIED.json,ramp.C,prepare-replay.py,fields/face9857-.437/dynamicMeshDict,replay-103954.out,check-1.21325.log}
sed -n '1,85p' "$q/prepare-replay.py"
grep -nEi 'Mesh OK|failed|Max skewness|non-orthogonality' "$q/check-1.21325.log" | tail -12
jq '{status,accepted_time_s}' "$root/trial-103955-three-day-s1/STATE.json"
~~~

1. 从 `stage-N-pass.json` 指向的静止段做私有副本，保留原边界、拓扑及 rank 共享点。证据来自实际 `prepare-replay.py`、`replay-103954.out` 和 `QUALIFIED.json`。与新的坏面不一致时，只沿用验证顺序。
2. 在获准的计算节点按该重放工具的实际输入格式工作。OpenFOAM 的并行终态质量命令曾见于 `native-final-checkMesh.log`，它可能写质量集合，务必限定到私有副本。使用实际生成的 `fluid` case 路径。

~~~bash
# 在独立计算节点工作会话内，PRIVATE_CASE 必须是新建的独立流体副本。
[[ "$(realpath -e -- "$PRIVATE_CASE")" == "$HOME"/ale-private-replay.*/fluid ]] && test -d "$PRIVATE_CASE/processor7" &&
  singularity exec --cleanenv -B /data/icto:/data/icto "$HOME/seagrass-fsi-ompi507-scotch-time.sif" \
  /bin/bash -c 'export WM_MPLIB=SYSTEMOPENMPI; source /usr/lib/openfoam/openfoam2512/etc/bashrc && export PATH="/opt/openmpi-5.0.7/bin:$PATH" LD_LIBRARY_PATH="/opt/scotch-compat/lib:/opt/openmpi-5.0.7/lib:/opt/openmpi-5.0.7/lib64:$LD_LIBRARY_PATH" && mpirun --oversubscribe -np 8 --bind-to none checkMesh -case "$1" -parallel -fileHandler uncollated -latestTime -allGeometry -allTopology -meshQuality' bash "$PRIVATE_CASE"
~~~

私有目录用 `mktemp -d "$HOME/ale-private-replay.XXXXXX"` 创建，并在分配到的计算节点将已验收流体目录独立复制到该目录的 `fluid`，核验没有指向生产场的待写链接。设置 `PRIVATE_CASE` 为该目录。容器的 OF 初始化以生产 `run-96764-container.sh` 内的真实路径为准。独立重放至少覆盖旧失败点及邻域，不能只看一帧 `Mesh OK`。随后用生产的持久重启语义做真实首窗、跨失败点与缓冲段验收。只有已接受的数据可以作为主线，并把修改、哈希、通过的范围和失败记录一并保存。

更详实的历史证据见[本仓库的跨作业复盘](../../../knowledge-base/experiences/2026-11-19-seagrass-ale-fsi-restart-practice.md)和[网格保护复盘](../../../knowledge-base/experiences/2026-11-30-seagrass-ale-fsi-mesh-guard-practice.md)。
