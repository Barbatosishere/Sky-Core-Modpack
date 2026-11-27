# 首章契约 v1：配方与任务对照

本表中的旧“世界燃料”任务继续保留矿物精炼代理与原ID。新增独立世界燃料物品、双产物加工与真实生产/供养任务见[熵增接入说明](entropy-integration.md)，旧记录不会被转换为真实供养证据。

已核对 `E:\mods\Sky Core\contracts\chapter-1.v1.json` 与本实例保存的 `skycore-chapter-1.v1.json`：内容、七条配方、注册 ID 和只读 API 均一致。按用户后续明确要求，实际接入现有 `minecraft/`，不采用早期拟建的 `pack/` 目录。

## 七条正式配方

配方均由生成的 `minecraft/kubejs/server_scripts/skypack/00_core_chapter_1.js` 按原 ID 发布；未安装 `skycore` 时跳过注册，不创建替代物品。

| 配方 ID | 核心确认的行为 | 对应任务或用途 |
| --- | --- | --- |
| `skycore:ch01/primordial_fuel` | 原版背包合成；本身不授予里程碑 | 为“世界燃料”的首次加工提供热源 |
| `skycore:ch01/stone_workbench` | 原版背包合成；本队放置后才登记 `workbench_placed` | 为“世界燃料”的首次加工提供机器 |
| `skycore:ch01/minerals` | 成功提交后登记 `minerals_refined` | 完成“世界燃料”的核心自定义任务；产出石英、红石 |
| `skycore:ch01/condensate` | 成功提交后登记 `condensate_obtained` | 为“岩层与土壤”和“生命萌芽”提供凝露 |
| `skycore:ch01/mineral_soil` | 产出矿质土，不新增核心里程碑 | 一部分转为普通泥土完成收集目标，另留两份供胚种与萌发 |
| `skycore:ch01/life_embryo` | 成功提交后登记 `life_embryo_created` | “生命萌芽”的真实前置；持有胚种不等于完成首树 |
| `skycore:ch01/first_tree` | 在本队矿质土完整生成树后登记 `first_tree` | 完成“生命萌芽”；章节权限由核心提升到 2 |

## 六个权威里程碑

`core_extracted → workbench_placed → minerals_refined → condensate_obtained → life_embryo_created → first_tree` 完整保留为核心内部证据链。其中 `core_extracted` 来自本队岩核实际交付材料，不来自配方。

任务书将前半段合并为“世界燃料”，以实际消耗燃料的 `minerals_refined` 为完成证据；后半段以 `first_tree` 为“生命萌芽”的完成证据。中间记录不另建可点击任务，也不通过收集物品补授，避免重复门槛或反向修改核心阶段。

“岩层与土壤”“岩石的结晶”“辐光照耀”是保留原章节结构的物品收集目标，不拥有世界解锁权限。核心记录可先于任务书的收集数量完成；FTB 只展示当前队伍的事实。

## 同步与联调边界

桥接读取 `dev.skycore.api.SkyCoreApi.snapshotJson(player)`，核对快照 `team_id` 与 FTB 实际队伍 UUID 后写本队 `custom` 任务。任务 ID 由 `tools/build_pack.py` 生成并以十六进制字符串传给 FTB。无提交按钮、不检测个人 advancement、不开放生产用授予阶段命令。

空快照、未知版本或队伍身份不一致时不写进度；每 100 tick 重查，并纠正 FTB 队伍数据复制/合并带入的外队关键记录。具体测试及尚未验收事项见 `validation.md`。核心 v1 已校验并安装到当前实例，安装摘要在 `skycore-installation.json`；整包运行与任务桥接仍须实际联调，不能由本对照推定通过。
