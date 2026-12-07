# 当前正式主线｜2026-12-07 澳门时间

现场快照时间 **10:15:25 CST（UTC+08:00）**。源自 HPCC 原生 `squeue/scontrol/sstat`、生产 log、preCICE 双方记录、最新正式段 marker 和文件，均经 [只读脚本](HPCC_STATUS.sh) 交叉检查。这是有时戳的交接记录，作业状态和可用容量随运行变化。

## 计算与科学进度

| 项目 | 已核实的现场结果 |
|---|---|
| 主作业 | **111313** `fsi-single-resume`，`RUNNING`，节点 `cpu-40-21`。目录 `/data/icto/$USER/seagrass-fsi558-runs.sNIpi9/production-space-resume-21975.rnvP2U` |
| 接力 | **111314** `fsi-single-relay`，`PENDING`，`afterok:111313`。目录 `/data/icto/$USER/seagrass-fsi558-runs.sNIpi9/production-space-relay.nOuaJl` |
| 活跃段 | `/data/icto/$USER/seagrass-fsi558-runs.sNIpi9/trial-111313-three-day-s1`，从 **2.197500 s** 到 **2.207500 s**。已从父作业 110622 的真实 CalculiX `STEP=172` 读入。首个新窗 **2.197625 s** 迭代 40 次接受 |
| 最新尝试的物理时间 | **2.200250 s**，来源 `fluid.log` 的 `Time =`。与已接受时间区分 |
| 最新双方成功收敛 | **2.200125 s**，流体和结构第 21 窗均 `Convergence=1`，该窗 4 次，累计 133 次。主作业仍继续写入 |
| 最新可用于续算的完整点 | **2.197500 s**，110622 第 12 段 `trial-110622-three-day-s12`。marker 在 `production-space-resume-20775.wJe2qA/stage-12-pass.json`，两路径都在项目根。已审计八分区各时间场、CCX `.rout` 与 kinematic、双方 80 窗、退出 0、末态 `Mesh OK.`。本段从 **2.187500 s** 接来 |
| 最新正式绝对叶尖位移 | **2.197500 s** 的 NTIP 105 节点均值 **X=+91.952646 mm、Y=+0.00000911 mm、Z=−37.601568 mm**。源 `production-space-resume-21975.rnvP2U/trial-110622-three-day-s12-tip.csv`。活动窗口的原生 Delta watchpoint 与绝对 NTIP 量分别处理 |
| 振荡 | 完整审计 1763 点，最大采样间隔 0.00125 s。两个回撤阈值 0.02 和 0.10 mm 均检出 **1.703750 s** 最大值 **92.511534 mm**。此后至保存点 X 减小约 0.559 mm，已有回动证据。未确认一个完整周期，`two_cycles_candidate=false` |
| 当前 Co/网格 | 活跃段近末打印流体 Co max **0.199829**、MeshCo max **0.122533**。2.200250 s 的网格保护样本最小体积约 **1.74571×10⁻¹¹ m³**，凹/严格质量/偏斜/正交/tet 失败计数为 0。在线保护输出以失败计数为主 |
| 最新完整点的末态网格 | 2.197500 s 最大非正交 **64.386593°**，最大偏斜 **3.838761**，最小体积 **1.745643×10⁻¹¹ m³**，凹单元检查通过，逐项失败计数为 0，`Mesh OK.`。上一段流体 Co 峰值 **0.201142**、MeshCo 峰值 **0.122543** |
| 最终目标 | 保持正式 150 mm 单株沿已验收谱系连续推进，直到两次完整可辨振荡周期或必须停机的物理/资源/重启失败。下一级为 111314，未发现已配置的再下一作业 |

## 运行环境和固定参数

- 正式镜像 `$HOME/seagrass-fsi-ompi507-scotch-time.sif`，以 `singularity exec --cleanenv` 进入。OF.com **v2512**，preCICE **3.4.1**，Open MPI **5.0.7**，CalculiX **2.20**。适配器版本记录为 OpenFOAM **1.4.0**、CalculiX **2.20.2**，现行结构入口是 `$HOME/hpcc-fsi/seagrass-implicit-20261111/scripts/native/bin/ccx_preCICE_persistent_v2`。
- Slurm `cpu`，1 节点、1 task、12 CPU、24 GiB，72 小时。pimpleFoam 使用 **8 MPI** 和 `uncollated` 文件格式。CalculiX 日志实际报 SPOOLES 等阶段最多 **4 线程**。`COMMANDS.json` 有两个真实启动命令。
- `pimpleFoam` 不可压、`Euler`，`adjustTimeStep no`，`deltaT=0.000125 s`，`maxCo 0.5`。coupling `parallel-implicit`，每窗 0.000125 s，每段 80 窗。IQN-ILS，残差和预条件 `residual-sum`，`QR2` 过滤阈值 1e-3，初松弛 0.1，`max-used-iterations=50`、`time-windows-reused=15`，每窗 **100** 次上限。Force/DisplacementDelta 严格相对容差分别 **1e-5**，50 条 IQN 历史列设置与耦合迭代上限是各自独立的配置。
- 固体从原始参考坐标注册，流体现有变形状态和 `pointDisplacement` 保留，`restartFromDeformed false`、Force-only 初始化与 `DisplacementDelta` 累加。固定的来流是从开始即 **+X 0.16 m/s**，无速度爬坡。
- ALE 为 `dynamicMotionSolverFvMesh` + `bladeQualityMotion`，经验证的原生 motion 库与 `seagrass591TransitionFile` 有效扩散系数。字典和库路径以 110622 与 111313 实际算例及其 hash 校验为准。当前流体网格实际 **282,332** 六面体，边界盒从 (-0.45,-0.15,≈0) 到 (1.2,0.15,0.45) m，约 **1.65×0.30×0.45 m**。

## 存储、内存和后台状态

| 项目 | 快照 |
|---|---|
| Data ICTO | **约 4.01 GiB** 可用，挂载视图 200 GiB。挂载 inode 使用约 1%，无耗尽信号。 |
| HPCC Home | **约 12.14 GiB** 可用，挂载视图 100 GiB。inode 使用约 1%。 |
| 节点/Slurm 内存 | 现场 `RealMemory=386000 AllocMem=202752 FreeMem=176788`，单位随 Slurm 节点字段。`MaxRSS=6,804,636 KiB`，约 **6.49 GiB**，24 GiB 配额。单独检查 OOM 事件和 cgroup，采样统计不能代表聚合峰值。`resources.jsonl` 现场显示旧时间戳，不能据此报告当前进程资源。 |
| 110622 的真实阻塞 | 2.197500 s 已通过后，下一段 `OVERNIGHT_SPACE available_GiB=2.51 private_input_GiB=0.44 output_allowance_GiB=2.5`，紧接 `RuntimeError: Insufficient free space for next stage and output`。这是 **Data ICTO 字节容量**，未发现此中断的 RAM/Slurm OOM 或 inode 证据。 |
| 已完成释放 | 111311 迁出并压缩三个旧失败长窗，Data ICTO 净释 **1.94 GiB**，校验记录 `$HOME/HPCC-Probe-archive-20261207.yD6nhf/archive-111311.out` 和 `moved.tsv`。111312 校验 F 盘归档后去除 Home 中转重复包约 **7.44 GiB**。实测包仍可读，`ARCHIVE_VERIFIED` 与 `home-released.txt` 已确认。 |
| 91543 独立备份 | `/data/icto/$USER/hpcc-fsi-backups/long-job-91543-FULL-BACKUP-20261119/BACKUP_COMPLETE.json` 显示 `FULL_THREE_DAY_91543_BACKUP_SHA256_VERIFIED`，2,786 个条目，源文件 1,680,556,554 字节，同时存在 `full-source-sha256-manifest.json` 与 Slurm 侧车。控制器每段直接校验此份。 |
| 无 Codex 待命时 | 111313 和已提交接力 111314 自行运行，空间检查、每段检查点、科学停止检查及上游校验随 Slurm 工作。已结束的压缩/迁移不重复运行。现场没看到项目定时清理、长期备份或第三个接力，空间不足时需要用户按手册干预。 |

## 验证状态与风险

- **已验证成功**：91543 完整备份、跨作业原始参考和增量语义、110622 完整检查点、111313 首窗从该点真实接受、旧试算归档释放及现有 Slurm 接力依赖。最近一段完整的正式结果仍锁定在 2.197500 s。
- **正在运行**：111313 第 1 段，111314 等待。Data ICTO 启动检查通过，容量只能支持近期段落，上一轮每段平均消耗约 **0.74 GiB**。网格距非正交 65° 余量约 **0.61°**，距内部偏斜 4 约 **0.16**。要继续留意网格热点及未来写盘。
- **独立对照**：二阶目录 `bdf2-comparison-12575.0LS7U5` 的 `comparison.json/csv` 是 104132 短程结果，禁止混入主链。六株及 250 mm 同样独立。
- **尚未验证**：0.00125 s 长窗替代正式计算、任意更大窗、完整水下两周期及全程网格/时间步收敛。三个长窗失败样本的流体 Co 实测分别为约 **2.069、1.532、1.532**，保存于对应 `trial-*-window-probe` 原生日志。不要移用其结果或降低保护。
- **监控盲点**：`sacct` 曾不能连接记账服务。初期原生迭代表文件可能暂时未刷盘，结合双方 advance、守护及期望首窗耗时判定。失败之后保留最晚完整 checkpoint 和更早的回退点。

[完整交接](CHATGPT_HANDOVER.md) · [操作手册](HPCC_COMMANDS.md) · [故障恢复](TROUBLESHOOTING.md)
