# 熵增与庇护：整合包第③步接入

本步只交付原实例的正式配方、任务、只读桥接、JEI说明、默认配置和检查工具。核心维护 `E:\mods\Sky Core`；本步未修改核心源码、未安装新JAR、未启用自然熵增、未修改已有存档。核心契约副本为 `skycore-entropy-shelter.v1.json`，包含第②步更新的玩家爆炸预警规则；其运行状态描述属于上游交付，不代表原实例已经安装或验收。

本页的“本步”指第③步历史交付。第⑦步现已安装0.1.1，并新增原实例图形客户端与正式专服联调证据，见[第⑦步验证](entropy-step-7-verification.md)；下方旧“待第⑦步”表不作为当前结果。

## 编辑源与生成

执行 `python -B tools/build_pack.py` 后再执行 `python -B tools/build_pack.py --check`。不要直接编辑生成文件。

| 编辑源 | 生成内容 |
| --- | --- |
| `docs/pack/progression.json` | 六章33项任务；中文及英文回退文字 |
| `docs/pack/milestone-mapping.json`、`tools/milestone_bridge.js.in` | `20_milestone_bridge.js`及`core-contract.json`中的独立证据映射 |
| `docs/pack/skycore-entropy-shelter.v1.json` | `01_entropy_shelter.js`三条正式配方、`defaultconfigs/skycore-server.toml` |
| `docs/pack/entropy-information.json` | 客户端`10_entropy_information.js`，通过本机KubeJS已确认的`RecipeViewerEvents.addInformation('item', …)`提供JEI说明 |

KubeJS不注册替代物品。配方必须四个新增注册项全部存在才发布，旧核心或核心缺席时跳过新增配方。JEI按实际存在的物品添加说明。现有八项首章资源与旧配方保持原样；没有新增模组或改动其他模组。

## 正式配方与无生命恢复

| 固定配方ID | 输入与热源 | 输出、时长和门槛 |
| --- | --- | --- |
| `skycore:entropy/world_fuel` | 残渣4、碎石4、石英1、红石1；热源原初燃料1 | 世界燃料1＋抗熵石1，200 tick，`minerals_refined` |
| `skycore:entropy/mechanical_anti_entropy_field` | 背包2×2：第一行碎石、原初燃料；第二行残渣、碎石 | 逆熵机1；同一配方用于重建，无额外免费恢复入口 |
| `skycore:entropy/mechanical_entropy_field` | 碎石8、石英2、红石2、抗熵石1；热源原初燃料1 | 熵增机1，400 tick，`minerals_refined` |

世界燃料沿用`skycore:stone_processing`的计数输入和`id/count`双产物格式；不能拆成两个配方、概率副产物或外部脚本发物品。任一输出堵塞时应整批暂停：不扣输入/热源、不发生产证据；清理后只提交一批。这是核心执行器的责任，静态校验不能替代堵槽实测。

岩核徒手提取碎石和残渣；4残渣制原初燃料。逆熵机恢复只用这三种材料，既不依赖抗熵石也不依赖木、水、电或生命。先恢复基础区块庇护，再以碎石制工作台、加工矿物、制造世界燃料扩展保护；首树的原六个核心里程碑和配方门槛不变。旧28次采集证据仅针对原首树路线，不代表加入燃料生产后的总采集次数。

## 真实任务与旧进度

旧`world_fuel → skycore:ch01/minerals_refined`保留为历史代理，所有旧任务/章节ID、任务定义和前置保留；`entropy-legacy-baseline.json`保存修改前的结构供脚本复核。原初燃料仍是工作台热源，不是新世界燃料。

首章末尾追加三个可选分支，不成为首树、第二章或其他旧任务的前置：庇护/恢复指南是教程；另外两项是无提交按钮、无物品奖励的`custom`任务。

| 任务键 | 权威证据 |
| --- | --- |
| `entropy_world_fuel_produced` | `skycore:entropy/world_fuel_produced`：本队工作台原子提交世界燃料和抗熵石双产物 |
| `entropy_world_fuel_supplied` | `skycore:entropy/world_fuel_supplied`：本队逆熵机真实扣除世界燃料并增加储存时间 |

两项均只以前有`world_fuel`任务为前置，彼此独立；获赠的合法燃料可以完成供养而不完成生产。核心仍独立验证实际行为，FTB任务不反向授予权限。`mapping`只读取旧`milestones`；新增`entropy_evidence_mapping`只读取新快照`evidence`，不从旧代理、背包或任务勾选推断。

桥接登录及每100 tick在服务端主线程查询。新同步先检查`entropyRuntimeReady`，读取`entropySnapshotJson`并验证schema 1、UUID和证据数组，匹配FTB实际队伍后才写显示。两个快照域各自校验/去重/隔离异常，任何一个失败不阻塞另一个。新API缺失、未就绪、null、未知版本或异常时保留新增任务状态并重试；旧Java API缺少方法时只记录一次诊断。有效快照会纠正合并带入的外队任务和父级完成标记，普通收集任务不清零。任务ID一直以十六进制字符串及Java装箱Long传递。

## 默认机制与启用顺序

默认无燃料保护所在16×16区块的完整建造高度；有燃料覆盖以机器所在区块为中心的3×3区块。逆熵优先于自然/机械熵增，保护取并集；耗尽只收缩本机扩展区。正常采掘、爆炸、活塞不能移除逆熵机；强制移除仅撤销本机UUID贡献，可按恢复配方重建。机械熵增机默认关闭，仅本队当前成员空手潜行右键切换；默认影响所在区块，全队离线暂停其执行。

每份世界燃料1200个有效服务端tick，上限76800 tick；按本队至少一人在线累计，多人不加倍，机器卸载仍计时，全队离线冻结且保留覆盖。停服不补算时间。未庇护区动植物即死，生存/冒险玩家先预警100 tick，再每20 tick受1点生命伤害；离开清除计时。预警期间熵增爆炸不直接伤害玩家，之后同时适用爆炸伤害；普通爆炸没有这项额外预警豁免。

自然/开启的机械熵增共用每维度1200 tick一次爆炸机会，强度4；所有维度每服务端tick共用上限：1次爆炸、64次候选检查、128次实体检查、256次植物检查。不强制加载或全世界扫描。所有参数与契约默认值一致，可由服务器配置调整，说明中的时间均按20 TPS换算。

`minecraft/defaultconfigs/skycore-server.toml`保留为参数参考模板，`naturalDimensions=[]`保持关闭。实测 NeoForge 21.1.265 从`minecraft/config/skycore-server.toml`加载服务端默认值；存档的`serverconfig/skycore-server.toml`存在时覆盖该文件。不能假定本版会自动复制`defaultconfigs`。需要某一存档启用自然场时，应先停服，将参考模板复制到该存档的`serverconfig/skycore-server.toml`，仅修改该覆盖文件；全局默认继续关闭，避免影响其他存档。生成器不修改实际生效的配置或任何存档。此优先级已用正式专服重启验证。第⑦步执行：

1. 停止客户端/专服，完整备份原实例的JAR、KubeJS、配置、任务定义与相应存档/队伍数据，记录摘要；保留旧发布包作为完整回滚单元。
2. 等待第⑥步正式发布及摘要，核对并备份旧核心后安装唯一新核心；不安装骨架或开发构建，不改其他模组。当前`tools/install_skycore.py`固定旧0.1.0摘要，不能用它安装新发布，须在第⑦步按正式交付更新并复核。
3. 用原Prism实例全模组和全新的独立QA存档验证，先保持自然场关闭。不要重用玩家正式存档或把旧首章QA结果当新验收。专服仅在测试类路径排除确认不支持服务端的客户端组件，原实例JAR保持完整。
4. 在QA中明确一个现有开局维度，为每队执行`/skycore shelter initialize <玩家> <维度> <x> <y> <z>`；位置必须加载、可替换且在建造高度内。`/skycore shelter status [玩家]`核对绑定及覆盖。同队同位置重试不得重复赠送；不同位置冲突，已毁机器须配方重建。
5. 各队庇护初始化成功后，才将该维度加入QA存档的`naturalDimensions`并按核心配置加载方式应用；检查保护与开局。QA全部通过后，正式启用仍须明确正式维度和逐队初始化，默认配置不预填维度。
6. 回滚必须停服并恢复同一备份中的存档及JAR/脚本/配置/任务。不要仅换回旧JAR、删除新SavedData或清空FTB进度；未知高版本存档应拒载，禁止重置绕过。

受庇护区保留本队在线10/30/60分钟衰退、保留建筑/已有生命/永久里程碑规则；生态衰退执行器和气候设施尚未实现，不计为本步完成。独立队伍世界、64槽、平台生成、门户和跨队贸易不在本次范围。

## 检查与第⑦步待验清单

本步命令：

```text
python -B tools/build_pack.py --check
python -B tools/validate_pack.py
python -B tools/validate_entropy_pack.py
node --test tools/milestone_bridge.test.cjs tools/entropy_content.test.cjs
java -cp minecraft/mods/rhino-2101.2.8-build.91.jar tools/CheckRhinoSyntax.java minecraft/kubejs/server_scripts/skypack/01_entropy_shelter.js minecraft/kubejs/server_scripts/skypack/20_milestone_bridge.js minecraft/kubejs/client_scripts/10_entropy_information.js
python -B tools/run_server_integration.py --legacy-core
```

`--legacy-core`只验证已安装旧核心与新增脚本共存，不是熵增验收。新发布安装后，不带该参数的入口检查新增配方/33项任务加载和旧桥接；其结果也不代替下表中的真实熵增行为和图形客户端验收。测试夹具只在实例外独立QA目录生成，不编入发布JAR。

| 必测场景 | 预期和证据 | 本步状态 |
| --- | --- | --- |
| 无木水电开局至首树并生产、供料 | 岩核与初始化逆熵机为起点，记录材料、旧六里程碑、独立证据和FTB界面 | 静态可达，实际待第⑦步 |
| 双产物两侧分别堵塞、容量刚好、重载 | 扣料/热源/双输出/证据原子一致，不重复提交 | 待第⑦步 |
| 无燃料/供料边界、负坐标、最高最低高度 | 区块0/1半径及完整高度；相邻区块、F3+G及只读场快照 | 待第⑦步 |
| 重叠、耗尽、强制移除和重建 | 仅本机贡献变化，其他保护仍有效；正常采掘/爆炸/活塞不能移除 | 待第⑦步 |
| 动植物死亡、玩家预警/渐伤/撤离 | 危险区与保护区对照；预警结束后爆炸伤害；抗熵石耐爆、不会自行庇护 | 待第⑦步 |
| 双队权限和真实任务 | 他队投料/切换拒绝不扣物品；供养与生产独立；旧代理/持有物不冒充证据 | 桥接模拟已测，实际待第⑦步 |
| 全队离线、多人在线、机器卸载、完整停服重启 | 在线计时不加倍、离线覆盖保留、卸载仍在线计时；新旧存档/任务状态保留 | 待第⑦步 |
| 全模组专服、原实例图形客户端和重启 | 加载新正式JAR、JEI说明及手工配方、任务界面/供料/首树操作；完整日志和摘要 | 新机制待第⑦步 |
| 多维度预算和加载区域限制 | TPS/MSPT、候选/实体/植物预算、无强制加载或追补爆炸 | 待第⑦步 |

第⑤步只读审查本接入及生成一致性，问题回到本责任步骤修复；第⑧步对正式安装和运行证据复审。必测项未通过不得报告整条流程完成。本步实际检查证据及文件摘要见`entropy-step-3-verification.json`。

首次交付时通过17项桥接回归、4项配方/JEI说明脚本检查、实际Rhino语法解析、生成一致性和恢复/首树资源可达性检查。独立QA目录`D:/MC/skycore-build/pack-integration/20261117T004545177018Z`的旧核心兼容性专服运行以0退出，2项真实GameTest通过：64条旧版配方、六章33项任务加载及真实FTB party的双队隔离/合并纠错。测试前后原实例模组、配置和KubeJS摘要一致。该轮未覆盖后来审查发现的可选证据误清章节问题，修复与最新证据见下节。

原生运行中保留了上游AnvilCraft缺失插件、better_lib语言空JSON、可选资源/标签/配方和BBL空标签等非致命诊断，没有修改相关模组；旧核心缺少熵增API的单次诊断也按预期被隔离，旧任务继续同步。新注册存在情况下的67条配方和JEI信息是静态验证，真实双产物执行、供养证据及图形显示仍按上表待验。

## 第一次审查修复：可选证据与合法章节完成

审查发现初次交付在有效空证据快照下会无条件删除章节完成标记，误伤升级后尚未生产/供料的合法首章。新增5项回归在原实现下均失败，失败证据保存在`entropy-step-3-evidence/review-1/before-fix-regression.log`。

生成源现按FTB Quests 2101.1.38的实际语义修复：先重置虚假证据任务；父任务使用`Quest.allTasksCompleted(teamData)`检查真实任务状态，清除陈旧父任务标记；再用`Chapter.getRelativeProgressFromChildren(teamData)`判断必需进度是否不足100，只有不足才清除章节完成。即使证据任务为0也能修复其陈旧父标记，但可选任务不影响合法章节。不能用`Quest.getRelativeProgressFromChildren`判断陈旧父任务，因为该方法会由自身完成标记直接返回100。

回归覆盖两证据皆空、仅生产、仅供养时登录/多轮轮询/重载后的合法首章与旧进度保留，以及可选虚假任务/仅父标记被清除但合法章节保留；外队合并带入的必需任务和章节仍须撤销。集成测试已更正可选分支不阻止章节完成的注释，恢复合法章节完成断言，并检查原队完成时间戳保持不变。最新结果与历史失败分开记录在交付摘要的`review_fixes`中。

修复后22项桥接回归和4项内容检查全部通过，生成一致性、配方/任务检查、实际Rhino解析通过。最终原生专服复测位于`D:/MC/skycore-build/pack-integration/20261117T045351791250Z`，退出0，2项真实GameTest全部通过，包括合法章节原时间戳保留及外队虚假父级撤销；原实例文件无变化。中间方案曾在`20261117T045143108683Z`因未清除外队父任务失败，失败结果完整保留在`review-1/intermediate-native-result.json`及其原始日志。此次复测仍为旧核心兼容性和FTB状态验证，新核心行为及图形客户端验收边界不变。
