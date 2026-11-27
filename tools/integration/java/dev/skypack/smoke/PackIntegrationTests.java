package dev.skypack.smoke;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.authlib.GameProfile;
import dev.ftb.mods.ftblibrary.icon.Color4I;
import dev.ftb.mods.ftbquests.quest.ServerQuestFile;
import dev.ftb.mods.ftbquests.quest.task.CustomTask;
import dev.ftb.mods.ftbteams.api.FTBTeamsAPI;
import dev.ftb.mods.ftbxmodcompat.neoforge.ftbquests.kubejs.FTBQuestsKubeJSWrapper;
import dev.skycore.progress.Milestone;
import dev.skycore.progress.TeamAccess;
import dev.skycore.progress.TeamProgressData;
import dev.skycore.api.SkyCoreApi;
import io.netty.channel.embedded.EmbeddedChannel;
import java.io.IOException;
import java.util.UUID;
import net.minecraft.gametest.framework.GameTest;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.GameTestInfo;
import net.minecraft.gametest.framework.GameTestListener;
import net.minecraft.gametest.framework.GameTestRunner;
import net.minecraft.core.BlockPos;
import net.minecraft.network.Connection;
import net.minecraft.network.protocol.PacketFlow;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ClientInformation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.CommonListenerCookie;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.gametest.GameTestHolder;
import net.neoforged.neoforge.gametest.PrefixGameTestTemplate;
import net.neoforged.neoforge.network.connection.ConnectionType;
import net.neoforged.neoforge.network.registration.NetworkRegistry;

/** QA classpath only. Never installed in the user's mods directory or a release JAR. */
@Mod("skypack_smoke")
@GameTestHolder("skypack_smoke")
@PrefixGameTestTemplate(false)
public final class PackIntegrationTests {
    public PackIntegrationTests() {}

    static JsonObject fixture(GameTestHelper helper) {
        var id = ResourceLocation.parse("skypack_smoke:fixture.json");
        try (var reader = helper.getLevel().getServer().getResourceManager().getResource(id).orElseThrow().openAsReader()) {
            return JsonParser.parseReader(reader).getAsJsonObject();
        } catch (IOException exception) {
            throw new IllegalStateException(exception);
        }
    }

    @GameTest(template = "empty", timeoutTicks = 200, skyAccess = true)
    public static void actualScriptsRecipesAndQuestDataLoad(GameTestHelper helper) {
        helper.assertTrue(helper.getLevel().getServer().isDedicatedServer(), "Exercise the dedicated-server code paths");
        var data = fixture(helper);
        var recipes = helper.getLevel().getServer().getRecipeManager();
        for (var value : data.getAsJsonArray("recipe_ids")) {
            var id = ResourceLocation.parse(value.getAsString());
            helper.assertTrue(recipes.byKey(id).isPresent(), "Real KubeJS recipe missing or rejected: " + id);
        }
        var file = ServerQuestFile.INSTANCE;
        helper.assertTrue(file != null, "Real FTB Quests file must be initialized");
        helper.assertValueEqual(file.getAllChapters().size(), 6, "Six chapters parsed by native FTB/SNBT");
        helper.assertValueEqual(file.getAllChapters().stream().mapToInt(c -> c.getQuests().size()).sum(),
                data.get("quest_count").getAsInt(), "All authored quests loaded");
        for (var entry : data.getAsJsonObject("task_ids").entrySet()) {
            helper.assertTrue(file.getTask(Long.parseLong(entry.getValue().getAsString(), 16)) instanceof CustomTask,
                    "Milestone must be a non-inventory custom task: " + entry.getKey());
        }
        if (!data.get("entropy_enabled").getAsBoolean()) {
            helper.assertTrue(recipes.byKey(ResourceLocation.parse("skycore:entropy/world_fuel")).isEmpty(),
                    "Old core must not publish entropy recipes");
        }
        System.out.println("SKYPACK_INTEGRATION_DATA_PASS recipes=" + data.getAsJsonArray("recipe_ids").size());
        helper.succeed();
    }

    @GameTest(template = "empty", timeoutTicks = 600, skyAccess = true)
    public static void realRhinoBridgeUsesPartyIdentityAndRepairsForeignProgress(GameTestHelper helper) {
        ServerPlayer first = player(helper);
        ServerPlayer second = player(helper);
        try {
            FTBTeamsAPI.api().getManager().createPartyTeam(first, "pack-qa-" + first.getUUID().toString().substring(0, 8),
                    "", Color4I.WHITE);
        } catch (Exception exception) {
            throw new IllegalStateException(exception);
        }
        UUID teamA = TeamAccess.team(first).orElseThrow();
        UUID teamB = TeamAccess.team(second).orElseThrow();
        helper.assertFalse(teamA.equals(first.getUUID()), "Exercise a real party UUID, not a player's UUID");
        helper.assertFalse(teamA.equals(teamB), "Two independent teams required");

        // Controlled fixture state tests the projection only; Core's seven GameTests cover real action evidence.
        var core = TeamProgressData.get(helper.getLevel().getServer());
        for (var milestone : Milestone.values()) core.grant(teamA, milestone);
        var file = ServerQuestFile.INSTANCE;
        var displayA = file.getOrCreateTeamData(first);
        var displayB = file.getOrCreateTeamData(second);
        var ids = fixture(helper).getAsJsonObject("task_ids");
        String fuelId = ids.get("world_fuel").getAsString();
        String treeId = ids.get("first_tree").getAsString();
        var fuelTask = file.getTask(Long.parseLong(fuelId, 16));
        var treeTask = file.getTask(Long.parseLong(treeId, 16));
        var bridge = FTBQuestsKubeJSWrapper.INSTANCE;
        // QA-only ordinary task state stands in for clicking the tutorial and
        // collecting chapter items. Never complete a custom/core task here.
        var chapter = fuelTask.getQuest().getChapter();
        var chapterCompletion = new java.util.Date[1];
        for (var quest : chapter.getQuests()) {
            if (!quest.hasDependencies()) {
                for (var task : quest.getTasks()) if (!(task instanceof CustomTask))
                    bridge.getServerDataFromPlayer(first).complete(String.format("%016X", task.getId()));
            }
        }
        helper.startSequence().thenIdle(140).thenExecute(() -> {
            var wrapper = bridge.getServerDataFromPlayer(first);
            System.out.println("SKYPACK_QA_BRIDGE_STATE tick=" + helper.getLevel().getServer().getTickCount()
                    + " players=" + helper.getLevel().getServer().getPlayerList().getPlayerCount()
                    + " core=" + SkyCoreApi.snapshotJson(first) + " ftb=" + displayA.getTeamId()
                    + " wrapper=" + (wrapper == null ? null : wrapper.getData().getTeamId())
                    + " task=" + bridge.getObject(helper.getLevel(), fuelId)
                    + " progress=" + (wrapper == null ? -1 : wrapper.getTaskProgress(fuelId)));
            helper.assertTrue(displayA.isCompleted(fuelTask), "Actual Rhino tick must mirror the party's fuel milestone");
            helper.assertFalse(displayA.isCompleted(treeTask), "Linear FTB prerequisites must still be respected");
            helper.assertValueEqual(wrapper.getTaskProgress(treeId), 0L, "Do not pre-fill a blocked linear task");
            helper.assertFalse(displayB.isCompleted(treeTask), "Other team must not inherit core progress");
            for (var entry : ids.entrySet()) {
                if (entry.getKey().startsWith("entropy_")) {
                    helper.assertFalse(displayA.isCompleted(file.getTask(Long.parseLong(entry.getValue().getAsString(), 16))),
                            "Legacy milestones cannot complete independent evidence: " + entry.getKey());
                }
            }
            wrapper.complete(treeId);
            helper.assertValueEqual(wrapper.getTaskProgress(treeId), 1L, "Simulate a legacy pending 1/1 value");
            helper.assertFalse(displayA.isCompleted(treeTask), "Legacy linear value is pending until prerequisites");
            // Supply the remaining ordinary first-chapter task fixture in its
            // authored order. Core milestones still originate only from A.
            for (var quest : chapter.getQuests()) {
                for (var task : quest.getTasks()) if (!(task instanceof CustomTask))
                    wrapper.complete(String.format("%016X", task.getId()));
            }
        }).thenIdle(140).thenExecute(() -> {
            helper.assertTrue(displayA.isCompleted(treeTask), "Actual Rhino tick must mirror first_tree after prerequisites");
            // Optional entropy quests do not count toward chapter progression.
            // All required legacy progress is sufficient, without fabricating evidence.
            helper.assertValueEqual(chapter.getRelativeProgressFromChildren(displayA), 100,
                    "Native FTB progression ignores incomplete optional entropy quests");
            helper.assertTrue(displayA.isCompleted(chapter), "Legal legacy chapter completion must remain");
            chapterCompletion[0] = displayA.getCompletedTime(chapter.getId()).orElseThrow();
            displayB.mergeData(displayA);
            helper.assertTrue(displayB.isCompleted(treeTask), "Native FTB merge must import the foreign completion");
            helper.assertTrue(displayB.isCompleted(chapter), "Native FTB merge must import the foreign chapter timestamp");
            helper.assertValueEqual(displayB.getTeamId(), teamB, "Merge must not change the real target team UUID");
        }).thenIdle(140).thenExecute(() -> {
            helper.assertFalse(displayB.isCompleted(treeTask), "Unchanged core snapshot must repair foreign FTB progress");
            helper.assertFalse(displayB.isCompleted(fuelTask), "Foreign fuel completion must also be removed");
            helper.assertFalse(displayB.isCompleted(treeTask.getQuest()), "Foreign parent quest completion must be cleared");
            helper.assertFalse(displayB.isCompleted(fuelTask.getQuest()), "Foreign fuel parent quest completion must be cleared");
            helper.assertFalse(displayB.isCompleted(chapter), "Foreign chapter completion must be cleared");
            for (var quest : chapter.getQuests()) {
                for (var task : quest.getTasks()) if (!(task instanceof CustomTask)) {
                    helper.assertValueEqual(displayB.getProgress(task), displayA.getProgress(task), "Preserve ordinary progress: " + task);
                    helper.assertTrue(displayB.isCompleted(task), "Preserve ordinary task completion: " + task);
                }
            }
            helper.assertTrue(displayA.isCompleted(treeTask), "Original party's legitimate progress must remain");
            helper.assertTrue(displayA.isCompleted(chapter), "Original party's legal chapter remains after more polls");
            helper.assertValueEqual(displayA.getCompletedTime(chapter.getId()).orElseThrow(), chapterCompletion[0],
                    "Legal chapter completion timestamp must not be deleted and recreated");
            helper.assertFalse(core.has(teamB, Milestone.FIRST_TREE.id()), "Display actions must never grant core authority");
            System.out.println("SKYPACK_INTEGRATION_TEAM_PASS");
        }).thenSucceed();
    }

    static ServerPlayer player(GameTestHelper helper) {
        // Vanilla's helper skips channel negotiation. Configure the mock through
        // NeoForge's testing API before real login/datapack-sync listeners run.
        var playerId = UUID.randomUUID();
        var profile = new GameProfile(playerId, "packqa-" + playerId.toString().substring(0, 8));
        var cookie = new CommonListenerCookie(profile, 0, ClientInformation.createDefault(), false, ConnectionType.NEOFORGE);
        var player = new ServerPlayer(helper.getLevel().getServer(), helper.getLevel(), profile, cookie.clientInformation());
        player.setPos(helper.absolutePos(new BlockPos(2, 2, 2)).getCenter());
        player.setNoGravity(true);
        player.setInvulnerable(true);
        var connection = new Connection(PacketFlow.SERVERBOUND);
        new EmbeddedChannel(connection);
        NetworkRegistry.configureMockConnection(connection);
        helper.testInfo.addListener(new GameTestListener() {
            private void cleanup() {
                var list = helper.getLevel().getServer().getPlayerList();
                if (list.getPlayers().contains(player)) list.remove(player);
            }
            @Override public void testStructureLoaded(GameTestInfo info) {}
            @Override public void testPassed(GameTestInfo info, GameTestRunner runner) { cleanup(); }
            @Override public void testFailed(GameTestInfo info, GameTestRunner runner) {
                if (info.getError() != null) info.getError().printStackTrace();
                cleanup();
            }
            @Override public void testAddedForRerun(GameTestInfo oldInfo, GameTestInfo newInfo, GameTestRunner runner) { cleanup(); }
        });
        helper.getLevel().getServer().getPlayerList().placeNewPlayer(connection, player, cookie);
        // GameTest's default world mode is creative; permission fixtures must
        // explicitly exercise survival rather than the administrator exception.
        player.setGameMode(net.minecraft.world.level.GameType.SURVIVAL);
        helper.assertTrue(TeamAccess.team(player).isPresent(), "FTB Teams must resolve the test player's identity");
        return player;
    }
}
