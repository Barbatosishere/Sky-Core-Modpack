# 隔离 Prism 客户端基线

2026-11-25 复核通过。客户端启用 JAR 286 个，交付运行文件 726 个，QA 快照 1549 个文件。Sky Core SHA-256 为 `9c982b2dc5a0184e1efddff9bc558c49c14fc5fcd72ae21432b6334ba3ff793a`。

- `client_setup.py` 从锁定文件构建模板。`perf-qa-20261125/client-template.sha256.json` 记录模板哈希，`client-mods.json` 记录客户端 JAR 哈希，`prism-*.sha256.json` 记录 Prism 缓存组件哈希。
- 隔离 Prism 根为 `perf-qa-20261125/prism`。每份实例在 `instances` 下有独立的游戏目录，`saves/perf-qa` 逐文件按固定快照恢复并校验。机器记录保存在 `perf-qa-20261125/host.json`。
- 新 Prism 根的试跑停在 `No Accounts`。正式启动复用已经登录的 Prism 11.1.1 进程，通过单独的实例目录联接指向各轮副本，并使用 `--offline SkyQaAlpha`。游戏日志证实单人世界以离线 UUID `6771e4b5-2b06-3e77-9b72-d1154676d8f1` 进入团队槽 0。启动器类路径逐文件哈希与隔离缓存清单对齐。
- 每轮 `1280×800`、Java `21.0.7+6-LTS`、`-Xms256m -Xmx5888m`。使用 RTX 2060 和 NVIDIA `610.88`，`D:` 为 NVMe。运行时日志、GC、类路径、计时和画面序列存放于 `perf-qa-20261125/runs`。

## 计时操作

选择单人游戏列表中显示为 `world`、目录名为 `perf-qa` 的唯一世界。点击 `Play Selected World` 产生 `t2`。原始快照每轮都弹出实验性世界提示，识别后立即点 `I know what I'm doing!`。在加载期按约 250 ms 间隔发送短按移动指令，保留世界 HUD 和首个可见移动帧。`t4` 取当前世界完整 `Starting JEI took` 行的采集时刻。用 `@minecraft stone` 搜索并打开石头配方。JVM 创建时间来自 Windows 进程时间并映射到单调时钟。

采集器以 60 FPS 为目标，实测采集速度随负载和桌面调度而变化。`frames.csv` 保留每张实际帧的单调时钟范围，`runs.csv` 记录计时点相邻帧最大间隔。移动判定还受 250 ms 探针间隔影响。各轮保留同一捕获方式，正式样本使用独立 JVM，重开另记。

## 保存卡住

在离线 `SkyQaAlpha` 初次打开固定快照、显示 HUD 和 JEI 后，按 `Esc` 进入暂停菜单，点 `Save and Quit to Title`。多次停留在 `Saving world` 超过 65 秒，标题未返回。进程超时后取两份 `jcmd Thread.print -l`，再结束该轮 QA JVM。拆开核对退出与写盘，已经观察到玩家数据写盘，但正常退出失败。

线程栈反复出现渲染线程位于 `Minecraft.disconnect` 内的 `GLFW.glfwWaitEventsTimeout`，集成服务端线程仍处于 tick 循环。日志记录了保存区块、玩家断开和 JEI 关闭。单次快照里出现的 XyCraft 或 ModernFix 栈帧只能定位当时正在执行的代码，尚未隔离触发组件。未计时的直接 JVM 诊断在一次较晚的手动保存中返回标题并退出，因此复测应固定是否从新快照进入、暂停到点击的间隔和窗口焦点。

## 基线实测

| 独立 JVM | 启动到主菜单（秒） | 选择存档到可移动（秒） | 选择存档到 JEI 日志就绪（秒） |
| --- | ---: | ---: | ---: |
| `client-b2` | 111.150 | 76.909 | 62.520 |
| `client-b4` | 109.276 | 83.438 | 59.924 |
| `client-b6` | 105.778 | 77.892 | 62.211 |
| 中位数 | 109.276 | 77.892 | 62.211 |
| 最大值减最小值 | 5.373 | 6.529 | 2.596 |

- 三轮均核验 286 个实际发现的顶层 JAR，并在物品栏打开 `minecraft:stone` 配方。JEI 的完成日志比首次可见移动早 14.389–23.515 秒。日志报告数据包初载 13.07–13.98 秒、JEI 初始化 21.24–22.98 秒。三轮 GC 单次最长暂停为 64–101 毫秒。采样点相邻帧最大间隔约 0.82 秒，实际采集速度约 15–17 FPS。
- `client-b1` 与试跑 JVM 有部分重叠。`client-b3` 的 JEI 点击切到下一页，`client-b5` 的自动输入未返回配方。三次尝试均保留时间和日志，排除在上表之外。
- 三个计时样本均在保存后超过 65 秒未返回标题，线程栈归档后强制结束，代码 `124` 来自采集器。`client-b3-reopen` 用另一 UUID 进入原版出生点，同一副本中仍可读取离线 QA 玩家的磁盘档案。其他重开结果见共享表和实际登录日志。
- 三轮正式样本的冷重开都以正确的 QA UUID 登录，进入保存时的位置。保存后的离线玩家背包与任务文件哈希和快照相符。`client-b4-reopen` 与 `client-b6-reopen` 的任务截图显示已有完成标记，`client-b2-reopen` 与 `client-b6-reopen` 的石头配方与原轮次一致。`perf-qa-20261125/player-offline-verification.json` 留存位置、背包和任务文件哈希。`*-evidence.sha256.json` 校验正式样本和冷重开的证据文件。

每轮证据目录包含 `events.jsonl`、`frames.csv`、`frames.zip`、`latest.log`、`debug.log`、`gc.log` 和保存超时时的线程栈。共享表还提供本轮运行参数证据和加载清单哈希。整包侧归因应优先复现单人暂停退出和重开身份差异。专服仍按步骤③的固定工况测量。
