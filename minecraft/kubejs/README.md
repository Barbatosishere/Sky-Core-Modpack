# 当前实例的整合包脚本

本目录直接属于当前 Prism 实例，不是另一份整合包工程。技术命名空间使用 `skypack`，展示名称尚未确定。

- `server_scripts/skypack/10_progression_recipes.js`：原始矿砂、动力加工、AE 启动以及电力/农业/灵魂仪式的配方衔接。
- `server_scripts/skypack/00_core_chapter_1.js`：按 Sky Core v1 契约发布首章配方及少量后续转换；缺少核心时不注册未知配方。
- `server_scripts/skypack/20_milestone_bridge.js`：核对核心与 FTB 的队伍 UUID，按只读快照同步本队自定义任务；不检测个人 advancement。
- `data/skypack/tags/item/trade_basic.json`：队际交易候选材料。最终交易权限还必须由核心检查队伍、解锁进度和物品组件。

首章岩核、燃料、生命创造及世界权限由 Sky Core 实现，本目录不重复注册这些物品或模拟核心状态。

任务源文件在 `docs/pack/progression.json`。修改后在实例根目录执行：

```text
python tools/build_pack.py
python tools/validate_pack.py
node --test tools/milestone_bridge.test.cjs
```

生成器只管理本包六章及本包命名空间的数据，不修改存档和现有模组 JAR。游戏内用 `/reload` 重载配方与数据，再用 `/ftbquests reload` 重载任务；首次安装核心模组须完整重启。
