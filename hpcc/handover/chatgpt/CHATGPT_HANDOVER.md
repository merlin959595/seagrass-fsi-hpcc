# UM HPCC 三维柔性水草 ALE–FSI 交接

> **2026-12-11 状态更新**　先读 [CURRENT_STATE.md](CURRENT_STATE.md)。113733 被管理员挂起，而且前驱 113732 已取消，完整恢复起点是 2.407500 s。恢复资格向 HPCC 核对后再提交。独立 0.00125 s 冷启动作业 117767 已触发 MeshCo 保护。不得为继续计算而扩大保护阈值、发布未接受数据或启用尚未实际重启的滚动淘汰。本文其余数值快照保留 12 月 7 日历史记录。

这套手册面向普通 ChatGPT。你在已登录的 [UM HPCC 终端](https://hpcc.um.edu.mo/)执行 Bash，ChatGPT 依据你返回的完整输出指导下一步。主线由 Slurm 运行。

| 文件 | 用途 |
|---|---|
| [CURRENT_STATE.md](CURRENT_STATE.md) | 交接时核实的作业、科学进度、检查点和资源 |
| [HPCC_COMMANDS.md](HPCC_COMMANDS.md) | 一键检查、各项查询、校验、备份和接力实操 |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | 真实历史故障、识别、恢复与验收 |
| [CHATGPT_START_PROMPT.md](CHATGPT_START_PROMPT.md) | 新 Chat 的首条消息 |
| [HPCC_STATUS.sh](HPCC_STATUS.sh) | 已在 HPCC 生产目录上实跑的只读检查脚本 |

在 HPCC 执行一次，复制由 `SINGLE-BLADE FORMAL FSI / READ ONLY` 到 `END SNAPSHOT` 的整段输出。

~~~bash
bash "$HOME/hpcc-chatgpt-handover-20261207/HPCC_STATUS.sh"
~~~

## 正式任务与停止标准

- 对象为 150 mm 单株柔性 HDPE 叶片，宽 10 mm、厚 0.4 mm，根部固支。流体 282,332 个六面体，生产终态 `checkMesh` 已核对。原始参考几何、材料、边界、拓扑及八分区冻结。稳态来流沿 +X，自初始时刻起 0.16 m/s，沿用实际 OF 边界与初始场。
- 正式原生双向 FSI 使用 Euler、固定流体步长和耦合窗 0.000125 s、parallel-implicit + IQN-ILS、Force 和 DisplacementDelta 各严格相对容差 `1e-5`。与长窗、250 mm、二阶对照、六株测试、规定运动重放和失败分支分别处理。大窗口实验需独立完成资格验证和用户批准才可晋升。
- 工程门槛为非正交角 <65°、内部偏斜 <4、边界偏斜门槛 20，原生严格网格检查无坏面、凹单元、负体积、失效面锥或分解四面体。Co 和 MeshCo 的项目验收上限为 0.5。`adjustTimeStep no; maxCo 0.5;` 中的 maxCo 本身不提供自适应降步或通用中止，须结合实际验收日志和原生保护判定。
- 每段 80 个共同接受窗口共 0.010000 s。双方退出 0、最终窗口同步、八个分区的流场与动网格和 CCX 重启完整、原生末态并行 `checkMesh` 为 `Mesh OK.`，才能发布 `stage-N-pass.json`。当前生产 `max-iterations=100`，保留严格收敛门槛。
- 当叶尖 X 向时序确认两个完整振荡周期时停止继续提交。控制器使用 105 个 NTIP 节点的平均 X 位移，完整采样最大间隔须 <0.001251 s。在 0.02 与 0.10 mm 两种回撤阈值下，至少五个交替极值，数量与类型一致，配对极值时间差 ≤0.0025 s。`TWO_CYCLES_CANDIDATE.json` 表示程序候选停止，应核验三次同相事件、两段周期、位移范围和受力时序。单个最大值、回摆、干态周期估计和三天墙钟均不能证实两周期。
- 当前批准目标是沿 91543 原始三天作业的已验收谱系继续向前。历史计划中的 5 s、8–10 s 或 30 s 不能代替上述现行停止标准。质量、重启、一致性、备份或 I/O 失败时停该链，已有接受结果保留。

## 资源故障定位

以下五项需要独立证据。10:06 的现场样本见 [CURRENT_STATE.md](CURRENT_STATE.md)。

| 资源 | 判断依据 | 这次查到的情况 |
|---|---|---|
| 节点物理 RAM | `scontrol show node` 的 RealMemory、FreeMem 等，必要时管理员节点事件。FreeMem 为瞬时值，登录节点 `free` 不能代表该计算节点 | 当前没有节点 OOM 证据 |
| Slurm 作业内存申请 | `scontrol` AllocTRES/Mem，`sstat` MaxRSS，记账可用时 `sacct` 的 OUT_OF_MEMORY、slurmstepd 或 cgroup oom_kill | 申请 24 GiB，实测 batch MaxRSS 约 6.37 GiB。MaxRSS 是采样统计，不准据此推算并行任务总峰值 |
| HOME 容量 | `df -hP "$HOME"`、可用的账号配额和报错、归档输出落点 | Home 当前约 12 GiB 可用。历史中转归档占用确实存在，本次主线触发器读的是 Data ICTO |
| Data ICTO 容量 | `df -B1 --output=size,avail "$root"`，`OVERNIGHT_SPACE`，`Insufficient free space` 或写入报错 | **110622 在 2.197500 s 通过后受此阻塞**。检查到 2.51 GiB，小于实际约 2.94 GiB 启动要求。三批归档后放行 111313 |
| 文件数/inode | `df -iP "$HOME" "$data"` 加 `quota -s` 读回。NFS 可不回报独立账号物件上限 | 两挂载文件系统约 1% 使用，当前无 inode 耗尽证据。此次 quota 没有报告账号细项，单独的文件数配额由 HPCC 确认 |

`No space left on device` 同时查字节及 inode，`Disk quota exceeded` 还要查用户或项目配额。`sacct` 在本项目出现过 `localhost:6819 Connection refused`，以 `squeue/scontrol`、程序退出记录及原生日志补证，记账故障单独列明。

## 生产内置及一次性维护

路径中 `$HOME` 和 `$USER` 在 HPCC 上自动展开。脚本保持现有版本，历史传输脚本只用作证据或按其明示用途运行。

| 机制与实际路径 | 触发、检查及成功证据 | Codex 关闭后 |
|---|---|---|
| `/data/icto/$USER/seagrass-fsi558-runs.sNIpi9/production-space-resume-21975.rnvP2U/three-day.py`，配合同目录 `three-day.sbatch` | 每段过场检查祖先、只读挂载、科学停止和空间。`verify_storage` 遍历计划私有复制的输入，要求剩余字节严格大于该值加 2.5 GiB。本次约 0.44+2.5 GiB。历史可重用的流体字段用硬链接暂存，待写文件和结构状态私有复制。日志 `OVERNIGHT_SPACE`、`HISTORY_STAGED`、`THREE_DAY_FSI_PASS` | **继续**。保护失败退出非零，等待人工处理 |
| `/data/icto/$USER/seagrass-fsi558-runs.sNIpi9/production-space-relay.nOuaJl/three-day.sbatch` | 111314 是已接入的后继。前驱通过 `RELAY_READY.json` 发布同步点，后继核对前驱身份与标记。段边界检查剩余墙钟，初始留 3 小时，实际单段超过该值就提高预留。发现前驱 `TWO_CYCLES_CANDIDATE.json` 导致科学停机时，接力直接正常退出 | **已排队的这一级继续**。没有看到 111314 之后预排的第三个正式接力 |
| `$HOME/HPCC-Probe-archive-20261207.yD6nhf/archive-resume.sh` | 一次性作业 111311。锁定 108106/108142/108989 三个旧失败长窗，核验正式检查点和归档依赖。`rsync -aH` 复制，`rsync -aHcni --delete` 干跑内容及路径比较，应无差异。保留验证后 Home 原样副本和原路径链接，仅清理已复制验证的旧位置。分段记录 `moved.tsv`。恢复提交后生成 `.tar.gz`、`gzip -t`、SHA-256。`ARCHIVE_VERIFIED` 已出现 | **这批已结束**。历史脚本内写死了前驱、旧作业号和提交指令，不能循环运行 |
| `$HOME/HPCC-Probe-archive-20261207.yD6nhf/home-duplicates.sh` | 一次性 111312。确认两份中转 tar.gz 与 F 盘哈希一致并保留 HPCC raw 以及 Data 链接目标，才移除同一内容的 Home 中转包。证据 `home-released.txt` 的 `VERIFIED_COPY` 和 `HOME_BYTES`，约 7.44 GiB | **已结束**。以后传到 F 盘要用户维持传输和本地校验 |
| `$HOME/HPCC-F-archive-20261206.U3h1kI/{stage-archive.sh,compress-gzip.sh}` | 110620/110624 的独立旧失败试算迁移与压缩。检查 `ARCHIVES_READY`、输出/错误、SHA 文件和 F 盘清单。`raw` 仍承载 96763、96764 的旧路径链接。空的 `.zst.part` 不能使用 | **已结束**。原路径仍有效，继续保留 raw |
| `$HOME/hpcc-storage-clean-20261205.XjyNcC/clean.py`、`$HOME/hpcc-storage-clean-late-20261205.AB7YBe/clean.py` | 已完成的白名单清理作业，`COMPLETE`、`deleted.tsv`、对应 Slurm 日志和依赖扫描结果是审计凭证。110316 日志记录清理 542 项，净释约 1.25 GiB。旧白名单与引用图是当日的快照 | **已结束**。新清理先重新核验三条任务、当前链接与旧备份 |
| `/data/icto/$USER/hpcc-fsi-backups/long-job-91543-FULL-BACKUP-20261119`，仓库 [backup-91543-full.py](../../three-day-resume/backup-91543-full.py) 和 [原提交控制器](../../three-day-resume/submit-91543-continuation.py) | 初始备份一次性完成。完整前/后源及副本 SHA-256 对照，标记 `FULL_THREE_DAY_91543_BACKUP_SHA256_VERIFIED`。现有生产每段运行中读取验证此备份。它是生产的直接依赖，即使阶段目录列表未列出也要保留 | 生产段的读取校验会继续。没有周期性全量备份调度的现场证据 |
| `$HOME/hpcc-chatgpt-handover-20261207/HPCC_STATUS.sh` | 手动读取 Slurm、日志、检查点、资源和回执，无求解进程，无作业提交，无归档或清理。运行进度由 `sstat`、`/usr/bin/time -v` 和原生日志监控 | **按需由用户运行**。现场只看到系统通用定时器，未看到项目的常驻定时清理或备份 |

### 允许处理的文件

1. **永久保留** 91543 原件、独立完整备份及清单。保留正式已通过的原始场、动态网格、结构重启和运动状态、preCICE 配置与原始注册坐标、力和叶尖原始时序、生产代码、库及容器、论文数据、验收记录。最近两个完整同步接续点保持原样可用。保留二阶对照和六株测试及其输入、已有验收/失败证据。
2. **可优先压缩** 已确认结束且独立的实验、复现日志和外部验证场。初筛候选为 12 月 1 日 `validation-hdpe250-amplitude-20261201.1l4Gdx` 与 `validation-hdpe250-recovery-20261201.1nT97K`，12 月 4 日清单合计约 2.13 GiB。本次未动两者。压缩前要核对两组验证作业、重启指向、硬/软链接、跨任务引用和目标盘容量。文件价值与引用未查清时保留。
3. **可清理** 准确归属、已经结束且经确认无引用的失效临时文件，或有逐内容校验和可恢复记录的重复占用。确认零大小 `.part` 无当前写进程后可清理，节省容量很小。输出与备份压缩先写到有空间的独立位置，校验完成再处理原目录。保留拒绝原因、必要坏面/参数/日志和历史结果。
4. **识别仍在用的对象** 先查用户全部 Slurm、WorkDir/Command/依赖；读每个正式控制器的 `settings.json`、`three-day.py … archives` 及单独资产路径。检查 `realpath`、`stat` 硬链接数、`readlink` 和 GNU rsync 干比。启动了早期作业或缺少检查点时不把旧路径名单当作完整引用图。主线 UID 下无运行中制图/独立任务只代表查询时刻。
5. **可恢复才算归档完成** `sha256sum -c` + `gzip -t` + `tar -tzf`，随后解压到新的临时目录，抽检或用独立清单全验，检查软链接和跨包依赖。压缩校验通过证明压缩流完整，原源逐文件一致性由归档前的清单或 rsync 对比证明。F 盘清单在 `F:\HPCC计算归档\2026-12-06\00_归档文件与校验清单.csv`。

## 人工协作循环

1. 用户登录 HPCC，运行一键检查并返回完整输出。遇到输出太长，先发送完整主要分节和结束标记，保留现场原件。
2. ChatGPT 读回各类时间、健康状态、上游依赖和可用资源。正常推进时保持运行。只有具体证据支持时才下发进一步诊断；每个代码块自带必要变量，使用当前实际路径。
3. 报告动作目的、影响范围和验收命令。准备删除、覆盖或取消前，先准确说明路径、Slurm ID、影响及可逆性，由用户决定并执行。新提交要求无同线运行者或新接力重复、检查点完整、空间预检通过。
4. 用户回传操作的原始结果和验证输出。ChatGPT 在新证据基础上更新状态并给下一步，不依赖本地文件、远程连接、定时提醒或旧聊天记忆。
5. 下一次检查优先看 `OVERNIGHT_SPACE`。小于实际预检值时，使用 [容量诊断与归档恢复](HPCC_COMMANDS.md#容量诊断和已验证归档) 先保护作业，不重复运行历史归档脚本。后继 `DependencyNeverSatisfied` 时，见 [接力与恢复](HPCC_COMMANDS.md#跨作业接力与恢复)。

其他来源为[真实跨作业与 G0–G3](../../../knowledge-base/experiences/2026-11-19-seagrass-ale-fsi-restart-practice.md)、[动态网格历史验收](../../../knowledge-base/experiences/2026-11-30-seagrass-ale-fsi-mesh-guard-practice.md) 和 [三天项目计划](../../THREE-DAY-TWO-CYCLES-MASTER-PLAN.md)。早期文件的「尚未验证」属于当时快照，当前生产结论以现场文件为准。
