# 隔离对照与回归记录

2026-11-26 复审返工完成。QA 世界经用户批准重新锁定为 `perf-qa-20261125/regression/approved-qa-20261126`（1549 项），客户端与专服空载、单玩家工况均按 B1/C1/B2/C2/B3/C3 串行完成。**结论：采用 1 项改动，FTB Backups `excluded` 由 `[]` 改为 `["*.neoforge-tmp"]`；Sky Core 沿用基线。** 该候选修复了可复现的定时备份缺档（稳定性判据三次连续通过），但空载专服 MSPT 中位数按严格判据退化 8.25%，超过 5% 的非退化门槛，协议自动判定为不采用（`adopt_candidate=false`）。2026-11-26 22:18 用户决定稳定性优先，作为例外采用候选；该例外及原判定均记入 `final-candidate/selection.json`。

复算命令：`python docs/pack/performance/regression_relocked_results.py --client-prefix reg3d`，输出 `perf-qa-20261125/regression/relocked-audit.json` 与 `relocked-runs.csv`。判定字段：`complete=true`、`all_samples_valid=true`、`nonregression_pass=false`、`performance_pass=false`、`candidate_backup_stability_pass=true`、`adopt_candidate=false`、`selected_config_sha256=8918825d…ae7`。以上为协议自动判定；按用户 2026-11-26 的决定改为采用候选 `7042eab9…3a13971`，见 `final-candidate/selection.json`。

## 复审意见逐项结果

| 复审要求 | 结果 | 证据 |
| --- | --- | --- |
| 1. 锁定快照与三组交替对照 | 通过。原快照无法恢复（缺 81 项原哈希内容），经用户决定重新锁定后重采全部基线与候选；客户端 12 次、专服 12 次全部有效 | `approved-qa-20261126/world-index.json`、`relocked-audit.json` |
| 2. FTB Backups 候选的调度、ZIP 与恢复 | 稳定性判据通过；协议因空载退化判定不采用，用户决定稳定性优先后采用。玩家在线时基线 B2 13:30 定时备份复现缺档；候选 C1/C2/C3 连续三次通过 ZIP CRC、1549 项恢复、任务逐字节一致与重进位置/工作台检查。空载 MSPT 中位数退化超阈值 | 各轮 `backup-restore.json`、`relocked-audit.json` |
| 3. 保存退出超时 exit 124 | 已归因并复测通过。原因是 QA 启动身份，不是整包或候选缺陷 | 见下文「保存退出归因」 |
| 4. 专服联机、保存冷重启、任务、配方、账本 | 全部通过 | 见下文「玩法与持久化回归」 |

## 客户端（直接 javaw，身份固定为 SkyQaAlpha/6771e4b5）

`reg3d-client-*` 12 次（6 首轮 + 6 冷重开）均 exit 0、非强制退出，日志含 `Stopping singleplayer server as player logged out`，无 FTB Teams 身份错误，JEI 石头配方视觉核验全部通过。

| 指标（首轮三次中位数） | 基线 | 候选 | 变化 | 基线极差 |
| --- | ---: | ---: | ---: | ---: |
| 启动至主菜单 | 114.086 s | 115.626 s | +1.35% | 2.904 s |
| 选择存档至可移动 | 89.221 s | 88.462 s | −0.85% | 5.888 s |
| 选择存档至 JEI 日志就绪 | 71.776 s | 71.835 s | +0.08% | 3.855 s |

三项均未达 10% 收益，也未超 5% 退化。`playable_to_jei_ms` 为负值属指标定义所致：「可移动」取画面首次随移动键变化，「JEI 就绪」取日志 `Starting JEI took`，本包中 JEI 早于可移动约 15 s，该差值不作判据。

## 专服（每轮 2 min 预热 + 5 min 采样，约 6000 刻）

| 工况 / 指标 | B1 | B2 | B3 | C1 | C2 | C3 | 基线中位 | 候选中位 | 变化 | 判定 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 空载 MSPT 中位数 (ms) | 3.073 | 3.762 | 3.262 | 5.108 | 3.049 | 3.531 | 3.262 | 3.531 | −8.25% | **退化超 5%** |
| 空载 MSPT P95 (ms) | 9.783 | 17.249 | 16.738 | 17.753 | 16.641 | 17.483 | 16.738 | 17.483 | −4.45% | 未超 5% |
| 单玩家 MSPT 中位数 (ms) | 8.810 | 4.733 | 4.226 | 4.713 | 4.150 | 4.074 | 4.733 | 4.150 | +12.31% | 未超基线极差 4.583，不计收益 |
| 单玩家 MSPT P95 (ms) | 29.393 | 12.490 | 11.197 | 12.384 | 11.512 | 11.276 | 12.490 | 11.512 | +7.83% | 未达 10% |

变化列正值为改善。诊断：

- 空载 C1 的中位数在采样窗口三个分段均偏高（5.88/5.37/4.00 ms），基线 B2 呈同样形态（5.23/4.66/2.78 ms），候选中位数 3.531 ms 落在基线 3.073–3.762 ms 范围内。候选只改变备份文件筛选，空载采样窗口内未发生定时备份，暂无机制解释该退化；但按协议严格判据，该项不通过。
- 单玩家 B1 明显偏高（8.81 ms，>50 ms 刻 145 个），去掉后基线与候选接近，收益不成立。
- `gc.log` 为轮转文件，最新段不覆盖采样窗口，不能直接比较 GC 次数。同窗 JFR 统计 B3/C2/C3 的 `jdk.GarbageCollection` 为 23/24/25，GC 无差异。
- 各轮热点线程分布（RCON、Netty、HttpClient 选择器、Server thread）基线与候选一致。

## 保存退出归因（复审第 3 项）

- 现象：Prism 启动的 `reg-client-b1`、`reg-client-b1-reopen` 以及本轮 `reg2r-client-*` 12/12 次保存退出超时，强制退出 124。线程转储显示渲染线程停在 `Minecraft.disconnect` 的 `waitForServer` 循环，集成服未停止。
- 根因：Prism 的 `--offline SkyQaAlpha` 保留当前 MSA 账户 UUID（f1daa915…）。集成服的单人所有者档案因此解析为 `Barbatosishere`，内存连接登录退回离线档案 `SkyQaAlpha`。`IntegratedServer.isSingleplayerOwner` 只比较名称，结果为 false，玩家退出时不调用 `server.halt`，客户端无限等待。
- 复测：`regression_direct.py` 以相同 JVM 参数直接启动 javaw，固定 `--username SkyQaAlpha --uuid 6771e4b5… --userType legacy`，快照、焦点处理与操作序列不变。12/12 次正常保存退出、冷重开一致。强制退出的轮次均未计入正常退出通过。
- 归属：测量环境的身份配置问题，不需要整包或 Core 改动。

## 玩法与持久化回归（复审第 4 项）

| 场景 | 结果 |
| --- | --- |
| 专服联机 | 单玩家 6 轮 QA 客户端均登录成功，工作台输入输出完成，`save-all` 返回 `Saved the game` |
| 专服保存与冷重启 | 12 轮均 exit 0，同一世界目录新 PID 启动；单玩家 6 轮重进后 UUID、位置与工作台产出一致 |
| 任务 | 12 轮重启前后两份 `ftbquests/*.snbt` 逐字节一致；3 次候选备份恢复中任务逐字节一致 |
| 配方 | 客户端 12 次 JEI 石头配方核验通过；专服工作台产出检查 6/6 通过 |
| 队伍账本 | `data/skycore_teams.dat`、`ftbteams/*` 重启前后不变 |
| Journey / 燃料账本 | `data/skycore_journey_worlds.dat` 重启前后结构不变（16 个键），仅 `Fuel` 与 `WeatherTick` 随重进运行推进（如 C3 燃料 76737→75889，天气刻 10360→14808），基线与候选一致 |
| 熵与天空岛数据 | `skycore_entropy.dat`、`skyblockbuilder/*.dat` 不变 |
| 客户端冷重开 | 6 对首轮/重开的维度、位置、背包一致，任务与队伍文件逐字节一致 |

## 无效与中断轮次

| 目录 | 原因 | 处理 |
| --- | --- | --- |
| `server-reg2-stone-c2-attempt1-invalid` | QA 客户端在等待 14:00 备份窗口时于 13:50:48 自行正常关闭，站台围栏填充命中未加载区块 | 原样保留并记 `retry-note.json`，第 2 次重跑有效；第 2 次等待期间客户端内存稳定在 7.53–7.55 GB，原因未查明，记为一次性环境问题 |
| `server-reg2-stone-c3-attempt1-interrupted` | 控制器所在后台 shell 达到 2 h 上限，16:20:07 被终止，未产生测量结果 | 原样保留，以独立进程重跑为第 2 次（`regression_server_retry_c3.py`），有效 |
| `reg2r-client-*` | Prism 启动，12/12 强制退出 124 | 作为 exit 124 的复现证据保留，不计入性能样本 |

## 最终制品

最终候选位于 `perf-qa-20261125/regression/final-candidate`，`files.sha256.json` 固定文件哈希，`selection.json` 记录用户决定、协议原判定与接受的例外指标。当前实例 `minecraft/config/ftbbackups2.json` 已替换为候选字节并核对哈希，Git 差异只有 `excluded` 一行。

| 文件 | SHA-256 |
| --- | --- |
| `overlay/minecraft/config/ftbbackups2.json`（采用） | `7042eab9d7398034f31a5f7844264507db9acdaef7c0ba31874ab333c3a13971` |
| `overlay/minecraft/mods/skycore-0.2.1-neoforge-1.21.1.jar`（未变） | `9c982b2dc5a0184e1efddff9bc558c49c14fc5fcd72ae21432b6334ba3ff793a` |
| `rollback/minecraft/config/ftbbackups2.json`（基线回退） | `8918825d748fa0f95a35ca2656ba3b8f2057d5e3979c6a327210e954bae1aae7` |

部署：客户端目标为 `minecraft/config/ftbbackups2.json`，独立专服目标为游戏根 `config/ftbbackups2.json`，均在 JVM 关闭后写入并核对上表哈希。回退时以 `rollback/` 中的基线字节覆盖同一位置。原基线制品 `final-baseline` 保留不变。Core 沿用步骤⑤结论，无独立候选。

## 已知风险与后续

- 已修复的问题：基线配置在玩家在线时，若定时备份恰逢 `.neoforge-tmp` 临时文件，ZIP 会缺 `level.dat`、玩家、任务与队伍数据（B2，1211/1549 项，本轮 3 次基线中复现 1 次）。候选 3/3 次通过。
- 接受的风险：空载 MSPT 中位数 3.262→3.531 ms（−8.25%），候选值在基线三轮范围 3.073–3.762 ms 内，暂无机制解释。建议后续在空载专服上按同协议追加对照，确认是否为方差；若确认真实退化，以 `final-candidate/rollback` 回退。
- 基线校验 `verify.py` 当前在固定文件阶段失败：`baseline.json` 固定的 12 个文件中 10 个哈希一致，缺 2 个，均为已不存在的归档目录 `six-chapter-step4-20261124/review2/runtime/server/libraries/net/neoforged/neoforge/21.1.265/` 下的 `win_args.txt`（`94020ff6…`）与 `neoforge-21.1.265-server.jar`（`1e2d1236…`）。该目录在本轮之前已缺失，与本次采用无关；`baseline.json` 不固定 `ftbbackups2.json`。同哈希副本存在于 `pack-candidate/server` 与各 `server-reg2-*` 运行目录。2026-11-26 22:31 经用户同意已从 `pack-candidate/server` 同哈希副本恢复这 2 个文件，固定文件阶段 12/12 通过。复跑结果：Java 运行时 3/3、客户端 JAR 286/286、客户端载荷 726/726（`ftbbackups2.json` 为采用后的 `7042eab9…`，其余 725 项与锁定清单一致）、固定 ZIP 726/726 通过；两条归档运行的 `deployment.json` 载荷 726/726、Core 与整包 ZIP 哈希一致。仍无法通过的是原锁定世界 `review2/runtime/worlds/final-new`（整目录缺失，即本轮重新锁定世界的原因）及两条归档运行的 `runtime/server` 模组目录（`review2`、`migration-retest/run-2` 均缺失），原哈希实物无法重建。改用经批准的 `approved-qa-20261126` 校验，1549/1549 一致（索引 SHA-256 `74516abc…bc84`）。`baseline.json` 与载荷清单未改动。

## 复审入口

- `perf-qa-20261125/regression/relocked-audit.json`：全部分组统计、门槛判定、备份恢复与冷重开一致性。
- `perf-qa-20261125/regression/relocked-runs.csv`：客户端逐轮计时。
- `perf-qa-20261125/regression/runs/server-reg2-*`：逐刻 `ticks.csv`、`hotspots.json`、`server.jfr`、`gc.log`、错误日志、`events.jsonl`、世界 ZIP、`backup-restore.json`、`reopen/persistence.json`。
- `perf-qa-20261125/runs/reg3d-client-*`、`reg2r-client-*`：客户端帧、日志、线程栈、加载 JAR 哈希与世界 ZIP。
- 控制器：`regression_relocked.py`、`regression_direct.py`、`regression_server_retry.py`、`regression_server_retry_c3.py`。
