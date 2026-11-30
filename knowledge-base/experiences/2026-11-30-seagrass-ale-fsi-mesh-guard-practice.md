# 三维柔性海草 ALE–FSI：动态网格保护、续算修复与建模前验收

# 3D flexible-seagrass ALE–FSI: dynamic mesh guards, restart repairs, and pre-production qualification

截至 2026-11-30，HPCC 主链 **103955** 第 15 段已验收至 **1.357500 s**。下文的时间均为全局物理时间。记录适用于本项目 OpenFOAM.com v2512、preCICE 3.4.1、CalculiX 2.20、流体 8 MPI 分区及 `0.000125 s` 耦合窗口。 / As of 2026-11-30, HPCC mainline job **103955**, stage 15, passed through **1.357500 s**. Times below are global physical times. This record applies to the stated project stack and coupling window.

## 中文

### 1. 下一次最先做什么

在正式跑 `t=0` 前，用预计的大位移叶形做一轮**规定运动网格预演**。把叶片从初态推到保守的最大顺流弯曲位置，加上回摆和可能的侧摆或扭转，用正式算例的根部约束、床面、运动边界条件、网格运动求解器及并行分区，逐步移动流体网格并检查。由结构预估、文献或既有单株结果形成运动包络。当前单株已有约 92 mm 的 X 向叶尖偏移可供同尺度工况参考，预计峰值仍需另行建立。多株还要考虑不同相位、最小株间间隙以及两株同时向同一区域挤压流体单元的组合。

1. **先改网格布局。** 优先审查叶根–床面、叶片两侧及叶尖、顺流加密出口、株间狭窄区域和 MPI 接缝。让加密区覆盖预计扫掠体积，在床面与运动带之间留出可承担剪切的多层单元。用渐变的单元尺寸和合理的方向性把变形分到更宽的区域，检查相邻网格尺度和层厚跳变。加密范围应由运动和流场解析需求共同决定。对薄叶片附近高长宽比单元，专项检查轴向是否与预期剪切、压缩方向相容，并结合壁面处理所需的 `y+`。
2. **预先选运动分布。** 用相同的规定运动比较原 `displacementLaplacian`、平滑的距离/区域扩散系数场，以及需要时的其他运动方案。让系数在物理边界和分区接缝处一致，检查在时间起点、过渡中和终点都连续。扩散系数属于 ALE 网格运动方程。入口速度、材料、根部固定和耦合设置各自保留原物理定义。沿同一路径检查界面坐标、床面和根部位移及全域网格。有显著的株间挤压时，先增大有效变形带或重新布置网格，再决定是否另行验证重网格与守恒映射方案。
3. **给动态极值留余量。** 本主链的严格门槛为非正交角度 65°、内部面偏斜度 4、边界面偏斜度 20，另有凹单元、体积、面金字塔、面分解四面体、插值权重和行列式等检查。可先把预计运动包络下的最大角度约 55–60°、内部偏斜度约 3 作为下一版网格的工程设计目标，再结合预演、网格收敛结果和资源调节。它们是建议留量。预演应保存坏面集合、面坐标和质量随位移曲线，尤其关注接近门槛的面是否成簇、是否反复出现在同一区域。
4. **做真实 FSI 放行。** 规定运动先筛掉几何脆弱方案，再让短程原生双向 FSI 覆盖初始加载、具有代表性的变形状态和一次真实跨作业重启。有转折数据时包括一次回摆。对比网格和时间步细化后的叶尖位移、界面载荷、峰值、相位和频率。真正的两个周期要从同一物理量的同向峰值或相位事件计数，例如三个可信同向峰值和其间两个谷值，并报告采样、幅值门槛和识别方法。

### 2. 主链上实际修了什么

| 原生失败证据 | 修正、重启和真实验收 |
| --- | --- |
| **93738，0.435250 s**，一面超过 65°，最大 **65.019574°**。此前相邻窗口为 0.435125 s。 | 从已验证的 **0.348500 s** 改流体 ALE 扩散系数，在 `0.3485–0.3785 s` 用 `seagrassRampedFile` 过渡到记录系数 `0.975`。94590、94591、94592 依次通过至 **0.438500 s**。直接沿用这套运动分布的 94593 在 **0.445000 s** 又超过 65°。 |
| **95720，0.451250 s**，最大 **65.020124°**。**96358，0.558250 s**，两面偏斜超限，最大 **4.000079**，角度仍为 **64.659747°**。 | 95719 从 0.4385 s 平滑切换 `0.975 → 0.960`，过渡窗 `0.4385–0.4435 s`，通过至 **0.448500 s**。96353 从该点引入近床与空间混合控制 `seagrassBedBlendFile`，在 `0.4485–0.4505 s` 切换至 `0.925`，当段通过至 **0.453500 s**，接力至 **0.553500 s**。96763 使用另一套 `seagrass558RampFile` 近床/上部空间权重和 `0.5535–0.5565 s` 参数过渡，通过至 **0.563500 s**。 |
| **96764，0.579375 s**，近床 `processor5/cell3535` 凹化。局部 C2 将故障推迟到 **0.580750 s**，转移为 `processor5/cell2758` 凹化。其关键面有向投影从 **−2.065 μm** 变到 **+0.204 μm**。 | 同一 **0.563500 s** 检查点下比较局部面扩散系数。C2 在一处按 8 层拓扑邻域使用 `0.85`，改善了原坏单元。随后尝试在 2758 周围 6 层再乘 `2.00`（98512），反而首步失败。改用相对 C2 的轻微衰减 `0.98`（98544），原生第一段通过至 **0.581500 s**，第二段在 **0.583750 s** 发生另一故障，两面越过 65°，最大 **65.001949°**。 |
| **0.583750–0.595500 s** 内出现连续的新局部瓶颈。98908 在 **0.590625 s** 凹化，99634 在 **0.591875 s** 凹化，99727 在 **0.595500 s** 偏斜保护触发。 | 先用 `seagrass583BandRampFile` 和后续掺混过渡控制 `0.58375 s` 附近坏面邻域，98851 通过至 **0.585500 s**，98908 第一段到 **0.589500 s**。随后分阶段试验局部运动及 `seagrass591TransitionFile`，99633、99726 分别通过至 **0.591500**、**0.594500 s**。在扩散运动之上加入 `bladeQualityMotion`，99989/99990 从 **0.594500 s** 连续通过至 **0.602500 s**。 |
| **100745，0.697500 s**，两面面分解四面体质量低于 `1e-15`。最大非正交约 **64.667707°**，最大偏斜 **3.841177**，`qualityFailed=1`，专用 `tetFailed=0`。 | 在 **0.682500 s** 检查点上以原生质量检查筛选包含四面体质量目标的局部运动候选，保留 `bladeQualityMotion` 框架和界面运动约束。100953 通过至 **0.702500 s**。该例须查看逐项面质量计数，专用计数和总质量检查可能涵盖不同判据。 |
| **101139，0.835125 s**，一面超过 65°。**101594，0.978000 s**，最大 **65.428090°**。 | 101594 从 **0.827500 s** 接入角度投影并调整叶片区域和内部网格修正分配，越过旧故障后继续分段运行。102364 从 **0.977500 s** 续算，对 `processor5` 的面 **10265/10266** 作定向修正，实际通过至 **1.057500 s**。该候选的一个外推形状仍有失败记录，需保留预演时域限制。 |
| **102364，1.065750 s**，一处凹化，最大角度只有 **64.239538°**。**103135，1.161250 s**，一面达到 **65.042500°**。 | 103135 从 **1.057500 s** 用 `processor5/cell2763` 的局部凸性余量修正，原生验收至 **1.157500 s**。103700 从此点对 `processor5/face10674` 及相关局部区域做非正交修正，候选目标余弦 `0.440`，原生验收至 **1.207500 s**。 |
| **103700，1.213250 s**，一面达到 **65.068490°**，导致严格网格保护停算。 | 回到 **1.207500 s** 的同步检查点。在私有副本对 `processor5/face9857` 与相邻内部点施加有界非正交投影，保留既有凸性和面质量控制，约束物理边界和 MPI 共享点。以已保存的数个状态及一个外推形状筛选候选 `face9857-.437`。在故障形状的几何重放中最大角度为 **64.394797°**。随后 103955 真实双向 FSI 首段通过至 **1.217500 s**，末态 **64.397979° / 3.840136**，后续验收至 **1.357500 s**，末态 **64.498364° / 3.849764**。 |

局部面/单元编号依赖拓扑与分区方式。修复时以坏面集合、物理坐标、近邻拓扑和相同构形定位，同时记录划分与库哈希。当前长链保留原网格连接关系、材料、根部和来流。修正作用于动态网格运动分配与内部点。长期生产证据覆盖至上述验收时刻。两个完整周期以及完整时间阶收敛仍待验证。104132 的 BDF2 短程对照验证的是流体端从 1.257500 到 1.262500 s 的二阶接续，与网格修复是两个独立的数值问题。

### 3. 哪些操作要特别小心

- **先读首个致命事件和严格计数。** `qualityFailed=1` 之后查 `Checking faces in error` 的具体项目，以及原生报告中的 `meshQualityFaces`。在 0.435250、0.583750、1.213250 s，传统 `Non-orthogonality check OK` 与更严格的 65° 超限计数同时出现。0.697500 s 的小四面体错误也出现在总质量计数里。流体先失败后 CalculiX 再退出时，要按日志时间排序判定因果。单独核对 Slurm `TIMEOUT`、`OUT_OF_MEMORY`、配额/写入错误、MPI 或耦合不收敛。磁盘配额与运行内存分别核对。
- **让旧变形场上的改动幅度有限且连续。** 对照试验中 `2.00` 相对 C2 的局部改动引起约毫米量级的首步局部相对运动，恶化近床单元。旧 `seagrass558RampFile` 的 `0.5535–0.5565 s` 过渡在 0.5635 s 已结束。对固定库的机器码审计还发现 `s=0` 提前返回，某个空间权重在 `s→0+` 出现跳变。若更换任意参考扩散场，应显式验证旧场到新场的过渡及并行一致性。可用正值场 `D(t)=(1−H)D_old+H D_new` 作为待验证设计，其中 `H=u²(3−2u)`，`u` 限制在 `[0,1]`。同时检查整个有效场的其他时间和空间因子。历史倍率和面编号只用于复现同一网格的试验。
- **对照首窗和故障点之后。** 先做低成本并行几何重放，比较未修复和候选方案，再跑第一个原生耦合窗口，并跨越原故障时刻及一段缓冲区。比较同一物理时刻的界面位移、叶尖轨迹、力/力矩、`Co`/`MeshCo`、求解残差、耦合迭代与质量余量。几何重放中的外推用于筛选，须由实际 FSI 验收。增大 PIMPLE 非正交校正次数、减小步长、改成 BDF2 等各自可作为独立试验，几何失效仍需直接解决。
- **明确物理连续性。** 保留原始参考注册坐标与已形变 ALE 检查点。本项目沿用 `restartFromDeformed false`、仅 `Force` 初始化、`DisplacementDelta` 从上个接受窗累积，保持 XML 和两端适配器一致。结构端同时恢复对应的 CalculiX 重启和运动状态。首步核对力的连续性、网格位移增量与绝对构形，避免重复施加已有变形。同时排查修改是否对载荷、位移、相位带来不可接受变化，并结合流体连续性误差和网格运动通量检查守恒。早期 G1 的 Fx 误差超过当时严格 1% 门槛，仍作为重启敏感性的证据保留。[跨作业与 G0–G3 经验](2026-11-19-seagrass-ale-fsi-restart-practice.md)

### 4. 如何让长程接力安全继续

1. **保护来源。** 原始 91543、历次通过关口的完整检查点、失败诊断及分析数据分开存放。原始目录保留独立完整逐文件 SHA-256 备份和复核记录。记录网格、区分物理与会话相对时间、固定字典、容器、库、源作业 ID、分区和 `dt`。文件硬链接可节约历史归档占用，但共享内容按只读处理，准备写入的文件私有复制。预留输出和备份空间，并实测恢复。
2. **只提交可恢复的检查点。** 流体与结构的 preCICE 日志都须接受相同最终窗口。核对 8 个分区的同一保存时间、`polyMesh/points`、`pointDisplacement`、`cellDisplacement`、`U/p/phi` 和实际格式需要的旧时刻历史，结构 `.rout` 与运动状态，以及两端退出状态、原生 mesh guard、末态并行 `checkMesh`。写入并读回完整后，原子发布 `stage-*-pass.json` 或 `RELAY_READY.json`。保留最近及前一个完整接力点，另定较稀疏的长期归档和叶尖/载荷输出间隔。
3. **时限内主动交接。** 这一主链使用每段约 **0.01 s / 80 窗口**，外层作业时限三天。用近期耗时与 I/O 预估留出交接时间。到下一段无法安全完成时，从已验证的最近阶段发布交接，正常退出，`afterok` 后继再次核查前驱作业 ID、检查点和清单。备份、网格、耦合或 I/O 异常令包装器以非零退出，记录根因并断链。查看 `squeue`、原生日志与状态文件，记账数据库异常时仍有独立证据。
4. **提前预警和复查。** 对每个接受窗或有代表性的稠密采样画出最大非正交、超限面数、内部/边界偏斜、最小体积和面分解质量等曲线，联查 `MeshCo`、耦合迭代数和界面力。随着坏面变为成簇、余量衰减或判据开始失败，缩短写盘/阶段间隔并从最后已验收状态开独立诊断。保护仍应在坏步出现时停算。设计目标是提高通过率和减少回滚，保障接力结果有效。

## English

### Start with the mesh-motion envelope

Before committing to a long run, drive the production mesh through a **prescribed-motion rehearsal**. Include the upright blade, a conservative downstream bend, the return path, and plausible lateral motion or twist. Use the intended wall and root constraints, motion solver, domain and MPI decomposition. The present case has accumulated about 92 mm of streamwise tip displacement by the evidence cutoff. Use that as an observed reference for this case and estimate the full design envelope independently. For multiple blades, include out-of-phase motion, the minimum inter-blade gap and simultaneous compression of the same fluid region.

1. **Design the mesh around where it must deform.** Inspect the root–bed junction, both blade faces, tip, downstream refinement transition, inter-blade gaps and processor interfaces. Cover the swept volume with appropriately oriented cells and leave several layers to absorb shear between the blade and the bed. Grade cell size and layer thickness smoothly. Inspect high-aspect-ratio cells under the expected compression and shear, and check that the wall resolution suits the chosen wall treatment.
2. **Qualify the ALE motion field.** Compare candidate diffusivity distributions using the same imposed trajectory. Make the effective field spatially and temporally smooth, verify the coefficient and displacement on processor interfaces, and preserve the prescribed blade, bed and root motion. Compare alternative motion solvers when warranted. A case whose envelope exceeds the capacity of the starting mesh needs a better mesh layout or a separately verified remeshing and conservative transfer workflow.
3. **Build in quality headroom.** This run enforces 65° non-orthogonality, internal skewness 4 and boundary skewness 20, plus separate geometry checks. Approximately 55–60° maximum and internal skewness around 3 over the prescribed-motion envelope are proposed design targets for the next mesh, subject to sensitivity and cost. Store the worst-face locations and trends, along with minimum volume, pyramid/tet quality, convexity and the relevant interpolation criteria.
4. **Qualify with native coupled FSI.** Test startup, representative deformation, and a real cross-job restart. Include a reversal once trusted trajectories make that possible. Compare mesh- and time-step-refined tip and force histories, peaks, phase and frequency. To claim two periods, identify three reproducible same-phase events, such as three maxima with two intervening minima, above a stated amplitude threshold and at adequate sampling.

### What was changed and what passed

| Native failure | Repair and verified outcome |
| --- | --- |
| **93738 at 0.435250 s**, one face at **65.019574°**, following the 0.435125 s window. | Restarted at 0.348500 s with a scheduled ALE diffusivity change. Jobs 94590–94592 passed through **0.438500 s**. The same motion distribution exceeded 65° again in 94593 at **0.445000 s**. |
| **95720 at 0.451250 s**, **65.020124°**. **96358 at 0.558250 s**, skewness **4.000079**, angle **64.659747°**. | Added successive diffusivity transitions, then a bed-region blend. The chain passed through **0.553500 s**. With a revised bed/upper-blade spatial weighting, 96763 passed to **0.563500 s**. |
| **96764 at 0.579375 s**, concave bed cell 3535 on rank 5. C2 moved the failure to cell 2758 at **0.580750 s**. A signed face-plane projection crossed zero. | C2 used a local `0.85` coefficient multiplier. A further `2.00` near cell 2758 made the first step worse. A small `0.98` adjustment relative to C2 let 98544 pass to **0.581500 s**, then two faces exceeded 65° at **0.583750 s**. |
| Subsequent concavity in 98908 at **0.590625 s** and 99634 at **0.591875 s**. Skewness failure in 99727 at **0.595500 s**. | Tested ramped spatial bands and successive local transitions, then added `bladeQualityMotion` on top of the diffusivity-based motion. Native jobs 99989/99990 passed from **0.594500** through **0.602500 s**. |
| **100745 at 0.697500 s**, two faces failed the decomposition-tet threshold of `1e-15`. Non-orthogonality and skewness were below their limits. | Screened motion corrections targeting tet quality from **0.682500 s**. Job 100953 passed the actual two-way FSI through **0.702500 s**. The controlling evidence was the detailed quality count, while the dedicated `tetFailed` counter read zero. |
| **101139 at 0.835125 s** and **101594 at 0.978000 s**, strict non-orthogonality failures. | Restarted at **0.827500 s** with angle projection and changed interior motion distribution. At **0.977500 s**, added focused repair for rank-5 faces 10265/10266. Job 102364 passed to **1.057500 s**. One farther extrapolated shape still failed in the candidate screen. |
| **102364 at 1.065750 s**, local concavity with maximum angle **64.239538°**. **103135 at 1.161250 s**, **65.042500°**. | Targeted convexity at rank-5 cell 2763, then non-orthogonality around rank-5 face 10674. Jobs 103135 and 103700 passed through **1.157500 s** and **1.207500 s**, respectively. |
| **103700 at 1.213250 s**, one face at **65.068490°**. | Restarted from **1.207500 s**. Applied a bounded projection to rank-5 face 9857 and neighboring interior points, preserving physical boundaries, shared MPI points and the existing quality controls. The selected candidate `face9857-.437` replayed the failed geometry at **64.394797°**. Native job 103955 passed to **1.217500 s** at **64.397979° / 3.840136** and subsequently to **1.357500 s** at **64.498364° / 3.849764**. |

### Repeatable diagnosis and restart

- **Find the first failure in the native logs.** The strict face-quality count can reject a mesh even when the generic non-orthogonality message says `OK`. In particular, `qualityFailed` can include a strict angle or decomposition-tet failure with the corresponding dedicated guard counter still zero. Inspect `meshQualityFaces` and map the faces by coordinates, cell neighborhood and processor decomposition before editing. Classify a mesh-triggered peer shutdown, instability, scheduler wall time, memory, and disk space or I/O using their separate evidence.
- **Preserve a continuous motion field.** A late change in ALE diffusivity redistributes interior displacement from an already deformed state. The `2.00` experiment produced roughly millimetric relative motion during its first failed step. The old ramp had already saturated at the recovery time. Its binary also revealed a conditional onset jump in one spatial factor. Qualify both the effective old-to-new field and its temporal endpoints. A positive, smoothstep blend between the old and new fields is one candidate to test. Design the treatment around physical regions. Repeating processor-local IDs or historical coefficients requires the same mesh and partition.
- **Run the checks in order.** Use the last synchronized checkpoint and an independent working copy. Compare the baseline and candidate with native parallel geometry replay at nearby shapes, followed by a native first accepted FSI window, passage beyond the old failure, and a buffer segment. Compare forces and moments, displacement, `Co` and `MeshCo`, residuals, iterations, and mesh margins at the same physical times. The project keeps the original topology and physical inputs while changing the mesh motion. `DisplacementDelta`, original reference registration, `restartFromDeformed false` and Force-only initialization preserve the tested cross-job protocol. The assembled ALE state and CalculiX restart must match the accepted time. See the [G0–G3 restart practice](2026-11-19-seagrass-ale-fsi-restart-practice.md).
- **Make relay release depend on the result.** Keep an independent, fully verified SHA-256 copy of the original job and adequate space for output and backup. Verify both participants, an identical accepted window, all eight fluid partitions, motion and field history, structural restart and kinematic state, native guards, and terminal `checkMesh`. Atomically publish the verified checkpoint marker. This chain used **80 windows / 0.01 s** per internal stage and three-day outer Slurm allocations. Reserve time for a clean handoff, validate the predecessor and its manifest, and use `afterok`. A numerical or integrity failure returns nonzero and stops the relay. Maintain an earlier rollback point and visualize proximity to the guard during production.

**Evidence boundary.** The production chain had valid checkpoints through 1.357500 s at this review. It still had to establish two complete oscillation cycles and solution sensitivity across the full motion. The separate 104132 run qualified fluid-side BDF2 restart over 1.257500–1.262500 s. Geometry replay, source review, and offline tests are intermediate checks that precede native coupled acceptance.

## 证据定位 / Evidence locations

- HPCC early chain: `three-day-resume-20261119/jobs/trial-<ID>/{STATE.json,fluid.log}`. Later chain: `trial-<ID>-<stage>/{STATE.json,fluid.log,FSI_SEGMENT_RESULT.json,native-final-checkMesh.log}` and the corresponding solver/coupling logs.
- Late diagnostics and promotion: `mesh-focus-pair.wb4W3g/QUALIFIED.json`, `mesh-convex-10575.7LZiKG/QUALIFIED.json`, `mesh-repair-116125-region.cpSmae/QUALIFIED.json`, `mesh-repair-121325.gPqO6T/{QUALIFIED.json,ramp.C,check-1.21325.log,replay-103954.out}`, `repair-restart-11575.jqxfSm/run-103700.out`, and `repair-restart-12075.5Gne37/{run-103955.out,stage-15-pass.json,three-day.py,three-day.sbatch}`. HPCC paths are relative to the corresponding project or run root. Raw logs, paths containing account information, and restart data are held on HPCC.
- [Pinned early 96764 geometry, candidate failures, and ramp binary analysis](https://github.com/merlin959595/seagrass-fsi-hpcc/blob/e32813837101d9a626e2c8d08d1313ae715cf8c3/hpcc/ale-repair-96764/README.md)
- [OpenFOAM mesh-quality definitions](https://doc.openfoam.com/2312/tools/pre-processing/mesh/generation/snappyhexmesh/meshquality/) · [preCICE OpenFOAM `DisplacementDelta` setup](https://precice.org/adapter-openfoam-config.html) · [preCICE implicit coupling checkpoints](https://precice.org/docs/couple-your-code/step-by-step/implicit-coupling/) · [Slurm `afterok`](https://slurm.schedmd.com/sbatch.html)
