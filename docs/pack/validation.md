# 本轮验证记录

目标：在现有 1.21.1 / NeoForge 21.1.265 实例中补齐整合包侧内容，不创建新实例。

## 已通过

- `python tools/build_pack.py --check`：14 个生成文件与编辑源一致。
- `python tools/validate_pack.py`：六章、30 个任务，ID 唯一、依赖无环、目标资源存在；52 条无核心配方及 64 条含核心契约配方的数据校验通过（48 条主线配方及 16 条兼容替换）。七条 `skycore:ch01/...` 与核心交付契约完全一致。
- `node --test tools/milestone_bridge.test.cjs`：9 项通过，覆盖缺核心、双队独立、快照未就绪/损坏、切队与 FTB 数据合并、UUID 不一致、保留的后续里程碑、未知快照版本、线性前置/旧待完成进度、父任务和章节标记清理且保留普通任务。测试使用模拟接口验证实际生成脚本的决策逻辑，不代替原生服务器测试。
- `python tools/audit_mods.py`：当前启用 286 个顶层 JAR，51 个嵌套 mod ID，未发现缺失的必需 mod ID 或顶层重复 ID。此扫描不判断所有依赖版本范围或原生链接。
- 原有 287 个 JAR 的 SHA-256 无变化：284 个保持启用，3 个完整归档。新增前置的来源与摘要在 `dependency-repairs.json`，归档依据与回滚说明在 `compatibility-repairs.json`。
- Sky Core 0.1.0 发布包已安装，大小 78,494 字节，SHA-256 为 `4f1813259d32b5f9919a100a4a50e7091a58586a64944e1c4c29889befe7b67d`，安装后再次核对一致。安装脚本 `tools/install_skycore.py` 拒绝覆盖不同内容的旧文件，记录见 `skycore-installation.json`。
- 实际 KubeJS/Rhino 引擎加载 4/4 个服务端脚本，加载为 0 错误、0 警告；原生数据与双队行为测试见下文。独立 Parser 检查仅作为语法补充，不代替这些运行结果。

核心交付报告 `E:\mods\Sky Core\docs\verification-v1.md` 记录：4 项 JUnit 与 7 项真实 NeoForge 服务端 GameTest 通过，包含首树闭环及压缩 NBT 写盘恢复。该报告的范围是核心及 FTB Teams 等依赖，不包含本实例全部模组/KubeJS/FTB Quests；整合包侧不将其冒充整包联调通过。

## 实际启动与兼容修复

完整 mods 的首次启动在依赖加载阶段失败，随后又确认了另外两处二进制不兼容。三份原始 JAR 均原样移至本实例的 `minecraft/mods-disabled`，摘要、依赖检查及回滚说明见 `compatibility-repairs.json`：

- `anvilcraft_kubejs` 要求铁砧 `[1.5.0,1.5.9999)`，实际为 `1.6.0+snapshot.2906`。
- `anvilcrafttransducers` 0.1-beta 引用 AnvilLib 2 已移除的 `dev/anvilcraft/lib/config/ConfigManager`。
- `appliedas` 0.5.0 的祭坛 Mixin 要求 `Map` 参数，当前 Astral Sorcery 2.0.3.59 为 `Set`，且附带祭坛配方使用旧字段格式。

BBLCompat 5.6.8 的染料配方使用只有一个标签子项的 `neoforge:intersection`。Mek 10.7.19 遇到空标签时调用该自定义原料不支持的 `getValues`，导致启动后崩溃。`05_compatibility.js` 将 16 个单子项 intersection 展开为等价普通标签；验证器逐条对比本地原始 JSON，保留原 ID、输入数和每次 64 的化学品产出。空标签仍然无输入，Mek 的不完整配方诊断会保留，但不再因此崩溃。失败证据：`D:/MC/skycore-build/pack-integration/20261115T184358707603Z/console.log`。

完整客户端 mods 直接放进专服类路径还会触发 Sodium Extra 的客户端类错误。客户端渲染 JAR 保持原样；测试入口依据 Modrinth 官方文件摘要和 `server_side` 元数据，仅从 QA 类路径排除 21 个不支持服务端的客户端组件，保留其他内容模组所需的公共依赖。分类和摘要在 `client-only-mods.json`，每轮实际排除名单在运行目录。这是服务端内容测试，不能称作图形客户端整包启动通过。

原生入口：`python tools/run_server_integration.py`，复用 Sky Core 现有 Gradle/NeoForge 工具。原 mods 直接进入类路径，配置/脚本为摘要校验快照，世界和日志仅写入实例外 `D:/MC/skycore-build/pack-integration`。QA 类不进入发布 JAR 或原 mods。

## 原生数据与双队行为已通过

最终证据：`D:/MC/skycore-build/pack-integration/20261115T191444812720Z`；机器可读摘要：`native-integration.json`。运行使用 286 个当前顶层 JAR 中的 265 个服务端内容 JAR；21 个客户端组件仅在 QA 类路径排除，原渲染文件未变。

实际结果为 `All 2 required tests passed`、进程退出 0，同时出现两个必需的成功标记：

```text
SKYPACK_INTEGRATION_DATA_PASS recipes=64
SKYPACK_INTEGRATION_TEAM_PASS
```

第一项通过真实 KubeJS/Rhino 与配方管理器检查全部 64 条配方 ID，原生 FTB/SNBT 解析出六章 30 个任务，所有里程碑任务均为 CustomTask。KubeJS 服务端脚本为 4/4，加载 0 错误、0 警告；添加 64 条配方、移除 42 条、添加失败 0 条。

第二项创建真实 FTB party 队伍 A 与独立队伍 B，使用 QA 控制的 A 队核心里程碑和普通教程/物品任务状态验证展示层。它验证线性任务前置、旧 1/1 待完成状态恢复、A 队正确完成及 B 队不继承，再调用原生 `TeamData.mergeData` 将 A 的进度合并到 B，确认核心快照不变时轮询仍清理 B 的关键子任务、父任务和章节完成标记，普通物品/教程的进度与完成状态保留，A 的合法进度保留，B 的核心权威不被反向授予。

测试不把控制的里程碑当作真实首树操作证据；岩核到树的动作链及 NBT 恢复由核心交付中的七项 GameTest 单独验证。本轮没有操作原实例的玩家存档或选定平台。

联调实际修复了桥接的三处问题：Rhino 的 `player.level` 属性遮蔽 `level()`；FTB 线性前置未满足时提前填入 1/1 不会正常登记完成；只重置子任务会残留父级完成标记。桥接现在等待前置、恢复旧待完成值，并通过原生同步 API 只清理父级完成标记。父级 ID 使用 `Long.valueOf(十六进制字符串, 16)` 的 Java 装箱值，避免 64 位 ID 经过 JavaScript number 丢位；该路径也在原生测试中通过。

测试适配仅存在于 `tools/integration`：GameTestServer 的默认专服标识/空资料服务不适用于本实例的 FTB Backups、SkyblockBuilder 登录监听，故提供专服标识与离线资料缓存；假玩家登录前调用 NeoForge `configureMockConnection` 建立已注册载荷支持。GameTest 发现只包含本包两项测试，避免其他模组附带的测试引用缺失的可选测试依赖。QA 类和适配未安装进原 mods，生产核心 JAR 未改动。

运行目录保存 `launch.json`、完整 `console.log`、`original-before.json`、`original-after.json` 和 `result.json`。最终 `passed=true`，受监测的原实例 `mods/config/kubejs` 文件前后摘要变化为 0。通过条件要求退出 0、两个成功标记都存在且原实例无运行时改动，单独的 Gradle 成功信息不能算通过。

日志中仍有上游非阻断问题：铁砧声明的 KubeJS 插件类缺失、BetterLib 空语言文件异常、若干可选掉落/配方/Curios 槽缺失、BBL 染料空标签诊断等。主线脚本不调用铁砧 KubeJS 插件；这些日志没有被静默清除，也不属于本轮全模组修复验收。

## 已核对的原生接口

直接读取本地目标 JAR 的资源/字节码：Create 6.0.10 的 1.21.1 `id/count` 结果及 `neoforge:single` 流体格式；AE2 的硅冶炼、充能器、震动仓及合成单元配方；Ars 的灌注室/源质罐和元素精华前置。

FTB Quests 2101.1.38 的 `CustomTask` 默认无按钮、进度上限为 1；任务 ID 的字符串格式为 `%016X`。FTB XMod Compat 21.1.14 的 `FTBQuestsKubeJSWrapper.INSTANCE`、`getServerDataFromPlayer`、`getObject` 及队伍包装器 `getData/complete/reset/isCompleted/getTaskProgress` 均已核对方法签名。原生 FTB 的建队复制及部分入队合并行为已纳入桥接回归。

## 原实例完整客户端已补测

后续按用户要求，直接通过原 Prism 实例加载全部启用客户端模组，两次独立 JVM 启动均进入图形界面并正常退出，退出码均为 0。真实客户端完成 28 次采集、背包合成、工作台处理到首树的完整材料链，余料为 36 碎石；六章中文、JEI 物品/手工配方、工作台进度与任务同步已检查。普通任务的额外收集数量在首树之后单独补发用于显示测试。

重启同一 QA 存档后，队伍 UUID、六个核心里程碑、章节 2 和树均保留，“生命萌芽”仍显示完成。详细环境、截图、原生日志、剩余问题和限制见 [客户端验证](client-validation.md) 与 `client-integration.json`；此轮不排除客户端组件，也不使用 QA 模组。客户端正常生成配置与存档，FTB Quests 自动排版后已恢复生成源的一致性。

## 尚未验收

- 正常独立专服 JVM 重启和独立图形客户端联机；当前已验证的是原客户端及其单机内置服务器的完整 JVM 重启。
- 多个真实客户端之间切队/合并后的重置界面同步；当前服务端双队纠错及单客户端完成/恢复显示已通过。
- 后续章节的飞行、气候、生态、认知和文明实际操作；空映射只保留任务，不会伪造完成。
- 64 组世界槽、离线休眠、持续供养与衰退、门户权限、队际交易执法及十队性能测试。
- 全部附属模组的动态配方、掉落和远程物流入口；`resource-audit.json` 只是静态候选清单。
- 独立代码审查尚未取得结论。

本轮服务端接入通过不表示六章已可通关或完整客户端整合包已可发布。首章人工步骤见 `first-chapter-playtest.md`；后续核心世界系统由 Sky Core 成员继续实现。
