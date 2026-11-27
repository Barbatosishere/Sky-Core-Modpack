# 0.2.0 复审修复的整合包验证

工具只写 `D:/MC/skycore-build/pack-review-fixes` 的子目录；核心源码由 Sky Core 成员维护。本轮完整备份为 `instance-backup/instance.zip`，逐文件摘要与备份摘要分别在 `manifest.json` 和 `verified.json`。0.2.0／`9ca61d…` 是被复审拒绝的历史负向对照。0.2.1 的复跑目录和安装状态见[本轮验证记录](../../docs/pack/review-fix-verification.json)。

## 固定的验证要求

- 使用Minecraft 1.21.1、官方NeoForge 21.1.265专服入口、已安装整合包的265个服务端JAR，以及独立的QA夹具JAR。客户端组件仅从QA服务端类路径排除，原实例不变。候选发布JAR独立复制并核对SHA-256。
- 通过原版下界门和末地传送门的原生处理，验证旧主世界未解锁拦截、解锁后的双队隔离、队伍天空岛来源和门户返回。模拟客户端使用既有 `configureMockConnection` API和NEOFORGE cookie，正常回复心跳与传送确认。模拟连接不是独立TCP客户端证据。
- 云核和雷暴核心各通过真实复苏仪处理后，等待实际雨／雷暴，使用同一台有归属的原版投掷器分别抛出1份粗制燃料。每份从0进度开始，必须经过4800个原生DAY实体刻，提交前一刻为4799，并存在连续4800刻晴昼窗口；最后由实际漏斗收回恰好1份世界燃料。禁止调用核心tick、写入进度或缩短配方时长。
- QA锁定正午以检验供养正常时的天气晴窗，目标tick rate可设为200以缩短墙钟等待，但每个游戏刻仍完整执行。固定预算为72000服务端刻。原实例配置、存档、自然熵默认值不变。
- 异常账本只在外部QA副本注入新版schema、坏NBT、重复槽、缺失Teams／Slot／envelope等故障。停服前后比较故障账本原始字节和既有队伍世界region文件摘要；不得由加载失败重建空表、覆盖账本或重新初始化既有世界。允许核心在启动阶段明确拒绝整个测试服启动，或正常启动后拒绝世界入口；两种结果必须分别记录。

## 命令

每个候选或故障场景使用不同目录。`prepare_runtime.py` 拷贝的是上一轮外部QA存档中的合法0.2.0账本，绝不读取正式 `minecraft/saves`。生产依赖库使用只读硬链接，模组和世界使用独立副本。

```powershell
python tools/review_fixes/prepare_runtime.py --directory D:/MC/skycore-build/pack-review-fixes/candidate --core <候选发布JAR>
python tools/review_fixes/build_fixture.py --directory D:/MC/skycore-build/pack-review-fixes/candidate
python tools/review_fixes/launch_runtime.py --directory D:/MC/skycore-build/pack-review-fixes/candidate --attempt first --fixture
python tools/review_fixes/run_cases.py --directory D:/MC/skycore-build/pack-review-fixes/candidate
python tools/review_fixes/rcon_client.py --directory D:/MC/skycore-build/pack-review-fixes/candidate stop
```

夹具编译直接使用现成的映射依赖和所选候选JAR，不调用核心Gradle任务、不修改或并发占用核心classes目录。QA夹具只放入实例外服务器；正式安装仅允许已验证的核心发布JAR、整合包生成文件和文档。

故障场景在启动前运行 `ledger_fixture.py --directory <独立QA目录> --case <故障>`；原合法账本保存在该目录的 `original-valid-ledger.dat`。若能启动，运行 `run_cases.py --directory <目录> --case ledger_probe` 实际尝试新队入口。正常停止或确认启动拒绝后运行 `ledger_fixture.py --directory <目录> --verify`。没有执行上述步骤时，不能将故障场景记作通过。

## 证据与保留的失败

每次启动、进程退出、fixture源码/JAR摘要、RCON请求与响应、原生case结果均独立保存。旧0.2.0负向对照使用 `run_cases.py --baseline-negative`，其结果字段为 `expected_failure_reproduced`，不能计为候选通过数。

初轮编译误用了带源码的依赖包、命令API返回类型不匹配、模拟客户端未初始化NeoForge通道，以及控制器误读上一启动的退出文件，都属于夹具失败。原始日志已保留；改正夹具未改变4800刻、产物数量、门户驻留时间或产品断言。

门户夹具首版按逐块邻居更新搭建门，导致门框完成前内部传送门方块被原版规则移除，未完成传送；该次结果无效并单独归档。现改为先搭完整框，再按原版 `PortalShape.createPortalBlocks` 的更新标记填充内部，同时断言门户方块持续存在。负向对照只有实际进入共享下界／末地才可记为复现，停在主世界不能算。

本轮状态与仍未执行的项目以 `docs/pack/review-fix-verification.json` 为准。旧15+27+4报告仅为历史，不自动继承到任何新制品。
