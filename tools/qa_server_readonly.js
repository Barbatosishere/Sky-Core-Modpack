// Copied only into the external loopback QA server. Never a production command.
// All endpoints read the published API or FTB state; none grant milestones/items.
(function () {
  var Api = Java.loadClass('dev.skycore.api.SkyCoreApi');
  var Component = Java.loadClass('net.minecraft.network.chat.Component');
  var EntityArgument = Java.loadClass('net.minecraft.commands.arguments.EntityArgument');
  var Position = Java.loadClass('net.minecraft.commands.arguments.coordinates.BlockPosArgument');
  var StringArgument = Java.loadClass('com.mojang.brigadier.arguments.StringArgumentType');
  var Quests = Java.loadClass('dev.ftb.mods.ftbxmodcompat.neoforge.ftbquests.kubejs.FTBQuestsKubeJSWrapper').INSTANCE;
  ServerEvents.commandRegistry(function (event) {
    var C = event.commands;
    function show(context, value) { context.source.sendSystemMessage(Component.literal(String(value))); return value === null ? 0 : 1; }
    event.register(C.literal('packqa').requires(function (source) { return source.hasPermission(2); })
      .then(C.literal('field').then(C.argument('pos', Position.blockPos()).executes(function (context) {
        return show(context, Api.fieldSnapshotJson(context.source.getLevel(), Position.getBlockPos(context, 'pos')));
      })))
      .then(C.literal('team').then(C.argument('player', EntityArgument.player()).executes(function (context) {
        var player = EntityArgument.getPlayer(context, 'player');
        return show(context, JSON.stringify({ legacy: JSON.parse(String(Api.snapshotJson(player))), entropy: JSON.parse(String(Api.entropySnapshotJson(player))) }));
      })))
      .then(C.literal('task').then(C.argument('player', EntityArgument.player()).then(C.argument('task_id', StringArgument.word()).executes(function (context) {
        var player = EntityArgument.getPlayer(context, 'player');
        var id = StringArgument.getString(context, 'task_id');
        var data = Quests.getServerDataFromPlayer(player);
        return show(context, JSON.stringify({ task_id: String(id), completed: data.isCompleted(id), progress: Number(data.getTaskProgress(id)) }));
      })))));
  });
})();
