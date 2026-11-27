# Sky Core 与整合包接口

熵增接入新增独立`entropy_evidence_mapping`和只读`entropySnapshotJson`。Sky Core 0.2.0 在旧 schema 1 快照中追加后续章节里程碑，旧六项记录和两个熵增证据保持原义。世界复苏仪、队伍世界及生态规则见[主线指南](mainline-guide.md)，本次实际安装与验证以[安装回执](skycore-installation.json)为准。

首章七条配方及六个核心里程碑与任务书的逐项对照见 `chapter-1-mapping.md`。

## 资源与状态所有权

Sky Core 注册核心方块、物品及配方序列化器，整合包发布正式配方实例。核心保存实际 FTB 队伍 UUID、里程碑、机器、稳定世界槽及供养状态；整合包不使用 KubeJS `persistentData` 另存一份世界权威状态。`skycore_teams` 保留 schema 1，新增独立 `JourneyMilestones` 字段；`skycore_journey_worlds` 单独持久化世界槽、初始化标记、燃料和断供在线刻。

整合包通过只读 `dev.skycore.api.SkyCoreApi.snapshotJson(ServerPlayer)` 将核心真实记录映射到 FTB Quests 的 `custom` 任务。这些任务默认无提交按钮、无个人物品或 advancement 自动检测，核心不需要提供 FTB 任务 ID 或展示层写接口。具体映射在 `milestone-mapping.json`，任务 ID 由生成器写入桥接和 `core-contract.json`。

桥接在登录时及每 100 tick 读取快照，覆盖重连、新成员加入、切队和脚本 reload；未就绪或格式错误的快照不重置展示。只有核心 `team_id` 与 FTB 实际目标队 UUID 一致时才写任务；每轮同队只处理一次。通过本版 FTB XMod Compat 的 `FTBQuestsKubeJSWrapper` 获取当前队伍包装器，并用十六进制字符串调用 `complete/reset/isCompleted/getTaskProgress`，避免 JavaScript 数值截断 64 位任务 ID。

已核对 FTB Quests 2101.1.38：创建队伍会 `copyData`，部分入队会 `mergeData`。所以桥接每轮都核对并重置与本队核心状态不符的关键自定义任务，不依赖个人 advancement，也不因核心快照未变化就跳过。它不清除普通物品任务或教程；核心绝不能从展示层反向授予权限。

桥接等待 FTB 线性前置完成后再提交关键任务，并重提旧版提前写入的 1/1 待完成值。撤销外队进度后，父任务仅在实际子任务未全部完成时清除标记；章节仅在排除可选任务后的必需进度不足100时清除标记，避免新增可选证据误清合法首章。清理通过 `TeamData.setCompleted` 完成，保留普通任务的数量与完成状态；传入的 ID 由十六进制字符串构造 Java 装箱 `Long`，不经过 JavaScript number。原首章证据见 `native-integration.json`，熵增接入及第一次审查修复的最新原生结果见 `entropy-step-3-verification.json`。

KubeJS 2101.7.2 / Rhino 2101.2.8 在 JavaScript 中将 `player.level` 暴露为属性，调用 FTB `getObject` 时必须传这个属性；`player.level()` 会被属性遮蔽并报错。生成模板与回归假对象均使用属性形式，原生验证记录见 `validation.md`。

`world_fuel` 保留 `skycore:ch01/minerals_refined` 的历史代理含义；真实世界燃料生产与供养仍走独立熵增证据。0.2.0 的首次飞行、天气、苔藓、生态、认知、村民、六种贸易与文明归档均有对应核心 ID，完整映射见 `milestone-mapping.json`。合成/拾取核心或商品不能授予这些记录。

## 首章必须可闭合

首个核心原型应支持：徒手取岩核材料 → 原初燃料 → 石质工作台 → 石英/红石 → 凝露/土壤 → 生命胚种 → 树。配方不能要求尚未获得的木材、水、电、粘液或其他生命材料。基础燃料应能启动原始冶炼，或明确提供另一种可用热源。

核心首章契约已导入 `skycore-chapter-1.v1.json`，七条配方按原 ID 发布到生成的 `00_core_chapter_1.js`。没有安装核心时跳过注册，避免使用未知 recipe serializer。核心八个物品/方块仍只由核心注册。

`chapter-1-additions.json` 补充碎石到圆石、矿质土到泥土、凝露加桶到水、首树后的熔岩和营养果实配方。三废石使用圆石和石英的原版合成。后两条加工需要核心的首树记录，配方输入与 v1 完全兼容；它们不授予核心固定映射之外的任何里程碑。

`first_tree` 必须来自本队生命创建操作。展示物品、拾取交易品和点击任务不授予核心记录。原初燃料仍为首章热源；逆熵庇护与0.2.0复苏仪分别接收世界燃料，不能把任何一处的储量报告为另一处的供养。旧熵增快照 `ecology_implemented` 描述原熵增后端，复苏仪的供养状态通过 `/skycore world status` 查询。

上游契约中的拟建 `pack/` 路径和原计划模式文字已被用户最新要求覆盖；技术 ID、配方字段和 API 沿用 v1。实际整合位置是当前实例 `minecraft/`，不另建实例或 pack 项目。

## 交易与世界隔离

`#skypack:trade_basic` 只是候选物品标签，不能单独允许交易。核心还需检查双方的解锁记录、来源与目标队伍、数量、物品容器组件和额外数据；所有未明确允许的物品或载荷拒绝进入交易通道。石材至少要求双方完成 `world_fuel`；橡木板和玻璃至少要求双方完成 `first_tree`。

队伍间只读参观；跨队换队需要管理迁移。跨队传送、掉落实体、共享频道、远程存储和背包载荷都必须纳入隔离验证。AE 量子桥及 Mek 跨维度传输在完成队伍约束前不应开放。

## 首轮验收

1. 从无木无水无电的起点取得树、可持续燃料、石英与红石，继而用当前脚本制造首批金属和安山合金。
2. 核心动作完成后，本队对应自定义任务完成；其他队伍保持原状。模拟 FTB 队伍数据复制后再次同步，外队关键记录被清理，原队合法记录保留。
3. 重载数据、重启服务器、新成员登录后可恢复已确认状态；失败或重复操作不重复发物品。
4. 未完成真实气候/生命行为时，用 `/give`、普通物品交易或勾选教程均不能解锁世界权限。
