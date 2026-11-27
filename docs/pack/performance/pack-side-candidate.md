# 整包侧候选与诊断

2026-11-25，步骤④交付。候选状态为静态与组件校验通过，运行验收交由步骤⑥。选择基线已复现的 FTB Backups 自动备份故障作为本次单文件候选。采用结果取决于同调度场景连续三次通过及共享协议中的其他指标、玩法回归。

## 基线复核

执行 `python docs/pack/performance/verify.py` 通过。客户端 286 个、两套归档专服各 265 个 JAR 的 SHA-256 与锁定清单一致，726 个运行文件、1549 个 QA 快照文件及 Java 运行时哈希通过。候选由已锁定的客户端与步骤③专服模板逐文件独立复制生成。

| 项目 | SHA-256 |
| --- | --- |
| Sky Core | `9c982b2dc5a0184e1efddff9bc558c49c14fc5fcd72ae21432b6334ba3ff793a` |
| 两端模组清单 | `7369f26ba3465e0772e65e60d22251c841a4679c9b22ad999436e5207b0c0334` |
| FTB Backups 1.0.28 JAR | `03f8e0c2f2a7b5140e3cfd362fca1613f311d7b5175096a41b030a6389796630` |
| 基线备份配置 | `8918825d748fa0f95a35ca2656ba3b8f2057d5e3979c6a327210e954bae1aae7` |
| 候选备份配置 | `7042eab9d7398034f31a5f7844264507db9acdaef7c0ba31874ab333c3a13971` |

## 单文件候选

运行文件 `minecraft/config/ftbbackups2.json` 的 `excluded` 从空列表改为 `["*.neoforge-tmp"]`。独立专服的对应位置为 `config/ftbbackups2.json`。

故障原始证据位于 `perf-qa-20261125/server-baseline-v2/runs`。`server-stone-enclosure-b1/initial/latest.log` 在 16:30 自动备份失败，缺失路径是 AnvilCraft 维度的 `an_redstone_signals.dat16405880455784921156.neoforge-tmp`。`server-stone-enclosure-b3/initial/latest.log` 第 3668 行在 17:00 自动备份读取 EnderIO 的 `enderio_conduit_network.dat8627212977907877020.neoforge-tmp` 失败，第 3676–3679 行指向 `FileUtils.updateZipEntry`、`packIntoZip`、`zip` 和异步备份入口。两次均有 `Failed to create backup`。

实际安装 JAR 的字节码显示，`FileUtils.zip` 对根文件及递归文件都先调用 `matchesAny(relativePath, Config.cached().excluded)`。匹配后跳过该文件。`matchesAny` 将起始星号解释为后缀匹配。`packIntoZip` 的存在性、可读性检查与后续属性读取、文件复制之间存在时间窗口。排除报错所用的完整后缀可让此类路径在读取前被跳过。

原始日志支持上述临时文件竞争假设。候选对自动调度竞争和正式世界恢复的效果仍需步骤⑥实测。

## 本地交付

统一目录为 `perf-qa-20261125/pack-candidate`。

| 路径 | 用途 |
| --- | --- |
| `client/` | 完整独立 Prism 实例模板，1017 个文件、286 个 JAR |
| `server/` | 完整独立专服模板，1096 个文件、265 个 JAR |
| `overlay/minecraft/config/ftbbackups2.json` | 可单独应用的候选文件 |
| `rollback/minecraft/config/ftbbackups2.json` | 基线字节副本 |
| `candidate.patch` | 一行 unified diff |
| `client.sha256.json`、`server.sha256.json` | 两端候选逐文件清单 |
| `static-validation.json` | 哈希、工具链、命令和组件结果 |
| `baseline-verification.txt` | 完整基线核对记录 |
| `FileUtils.javap.txt`、`Config.javap.txt`、`ConfigData.javap.txt` | 实物 JAR 的实现证据 |
| `component-check/` | 三组基线与候选 ZIP 及小型合成夹具 |
| `diagnostic-inputs.sha256.json`、`diagnostic-excerpts.json` | 基线诊断输入哈希与带行号日志摘录 |
| `evidence.sha256.json` | 本交付目录内证据的逐文件哈希 |

每端清单与源模板逐文件比较，仅备份配置产生差异。源模板复核通过。两端继续使用基线 Sky Core。复制数据约 1.19 GB，静态检查完成时 D 盘空闲约 3.64 GB。运行前重新检查剩余空间。

## 静态与组件校验

`pack_candidate.py` 复用基线核对函数，生成独立副本、差异及回退字节，随后编译并执行 `BackupExclusionCheck.java`。校验直接调用安装 JAR 的 Jankson、ConfigData、Config 和 FileUtils。编译器为 Microsoft javac 21.0.10，目标 `--release 21`。执行 JVM 为锁定的 Prism Microsoft Java 21.0.7，三个运行时文件哈希与基线一致。

- 配置按模组自身解析器读取。通过反射比较所有公开配置字段，唯一差异为 `excluded`。
- 10 个路径案例通过。两个基线报错路径匹配，8 个持久文件或其他后缀路径保留。
- 三组按基线、候选顺序调用实物 `FileUtils.zip`。基线 ZIP 每组保留 10 个数据文件，候选每组保留 8 个数据文件。逐项读回文件内容通过。
- 夹具覆盖 `level.dat`、`level.dat_old`、原 QA UUID 玩家数据、EnderIO 与 AnvilCraft 最终 `.dat`、任务文件，以及两个近似后缀。`session.lock` 由模组现有逻辑处理。
- 正式客户端或专服候选启动次数为 0。正式世界备份恢复、定时调度竞争及性能阈值待步骤⑥验证。

## 应用与回退

步骤⑥可从两端候选模板分别恢复新的运行副本，并从共享 QA 快照恢复世界。模板中的原始启动参数、画面设置及专服库用于继续复用既定协议。若使用测量脚本先覆盖 726 个基线运行文件，应在该恢复动作后应用候选 overlay，随后记录配置输入 SHA-256。专服应用到游戏根的 `config/ftbbackups2.json`，客户端应用到实例内 `minecraft/config/ftbbackups2.json`。

单文件应用前核对目标配置为表中基线哈希，复制 overlay 后核对候选哈希。模组可能重写配置排版，启动前输入哈希和运行后解析字段分别存证。回退时关闭对应隔离 JVM，将 rollback 文件复制到同一位置，并核对基线哈希。恢复失败或存在其他改动时，从源模板和 QA 快照重新建立该轮。

专服采样继续使用步骤③模板里的 `kubejs/server_scripts/98_perfticks.js`，SHA-256 为 `71ebd87455036600d30663e52f9713ab3847f2d786f13ec1f6859d1d7871f6fe`。本地 `docs/pack/performance/98_perfticks.js` 是另一版本，SHA-256 为 `ef314c6bb91744e3cd0b7a02f02320de6d04031ec3bda27ac55af3c7388daedf`。候选专服模板已核对采用步骤③版本。单玩家沿用隔离玻璃站位和步骤③固定投料序列。

## 诊断与复测边界

合金炉目录构建在六个有效专服轮次中均为 33181 条配方、36 个来源，耗时依序为 10164、10216、9824、10345、11272、10868 ms。`useless_mod-common.toml` 提供按来源启用配方转换的开关。这些开关影响配方供给，当前证据不足以形成满足已验收配方行为的配置优化候选。保留日志、配置与 JAR 哈希供后续定位。

客户端 `client-b2`、`client-b4`、`client-b6` 的保存退出超过 65 秒。渲染线程位于 `Minecraft.disconnect`，集成服务端线程仍处于刻循环。`client-b6/save-threads-2.txt` 的服务端栈包含 ModernFix 的任务等待包装，单个栈帧的出现尚不足以确认触发组件。沿用三轮原始线程栈、日志与计时结果作为诊断证据。

步骤⑥需要交替测试基线和候选，匹配自动备份 cron 边界、玩家在线条件与固定机器负载。保持现有半小时调度，在覆盖原失败时段的场景连续三次验证自动备份成功，逐 ZIP 校验可读性并在新隔离目录恢复实际 QA 世界，核对原玩家、维度数据、任务与机器产出。手动保存、组件 ZIP 和手动备份各自记录结果。

其余指标按共享协议检查中位退化上限 5%。客户端同时复测同一快照、同一 UUID、暂停操作和焦点条件下的保存退出。任何一项验收缺失或发生回归时沿用基线，并保留原始记录。
