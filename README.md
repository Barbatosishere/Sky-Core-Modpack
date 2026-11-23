# Sky Core 整合包

基于 Sky Core 的科技与魔法空岛整合包。6 章 35 项任务从第一棵树开始，引导队伍解锁 Create、AE、工业供电和独立维度。[主线指南](docs/pack/mainline-guide.md)

## 安装

1. 在 Prism Launcher 创建 Minecraft **1.21.1**、NeoForge **21.1.265** 实例，并选择 **Java 21**。
2. 将本仓库 `minecraft/` 的配置、脚本和数据复制到实例的游戏目录。更新旧实例前请先备份配置与存档。
3. 根据 `mods.lock.json` 安装 286 个固定版本的模组。CurseForge 条目提供 `project-id` 和 `file-id`，Modrinth 和 GitHub 条目提供下载地址。`minecraft/mods/.index/` 保存对应的 Prism 来源记录。
4. 将 JAR 放入实例的 `mods/`，按 `mods.lock.json` 中的 SHA-256 核对。已有整合包实例可以复用校验匹配的文件。

Sky Core 固定为 `0.2.1`。[Sky Core 下载](https://github.com/Barbatosishere/sky-core/releases/tag/v0.2.1)

AnvilCraft 固定为 `1.6.0-rc.1`。[CurseForge 文件 9556690](https://www.curseforge.com/minecraft/mc-mods/anvilcraft/files/9556690)

Compact Mekanism Machines Plus 固定为 `0.4.0`。[CurseForge 文件 7005423](https://www.curseforge.com/minecraft/mc-mods/compact-mekanism-machines-plus/files/7005423)

## 维护任务

编辑 `docs/pack/progression.json` 后运行 `python tools/build_pack.py`，重新生成 FTB Quests 任务和相关数据。

```sh
python -B tools/build_pack.py --check
node --test tools/entropy_content.test.cjs tools/journey.test.cjs tools/milestone_bridge.test.cjs tools/world_fuel_content.test.cjs
```
