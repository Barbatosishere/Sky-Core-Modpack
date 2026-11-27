package dev.skypack.smoke;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import dev.ftb.mods.ftbquests.quest.ServerQuestFile;
import dev.ftb.mods.ftbxmodcompat.neoforge.ftbquests.kubejs.FTBQuestsKubeJSWrapper;
import dev.skycore.CoreContent;
import dev.skycore.api.SkyCoreApi;
import dev.skycore.block.WorkbenchBlockEntity;
import dev.skycore.entropy.EntropyContent;
import dev.skycore.entropy.EntropyRuntime;
import dev.skycore.entropy.FieldMachineBlockEntity;
import dev.skycore.progress.Milestone;
import dev.skycore.progress.TeamAccess;
import dev.skycore.progress.TeamProgressData;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.gametest.framework.*;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.BlockHitResult;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.gametest.GameTestHolder;
import net.neoforged.neoforge.gametest.PrefixGameTestTemplate;

/** QA-only fixtures use real release classes, KubeJS recipes and native FTB/Rhino. */
@GameTestHolder("skypack_smoke")
@PrefixGameTestTemplate(false)
public final class EntropyIntegrationTests {
    private static final String PRODUCED = "skycore:entropy/world_fuel_produced";
    private static final String SUPPLIED = "skycore:entropy/world_fuel_supplied";

    static JsonObject snapshot(ServerPlayer player) {
        return JsonParser.parseString(SkyCoreApi.entropySnapshotJson(player)).getAsJsonObject();
    }
    static JsonObject field(GameTestHelper h, BlockPos pos) {
        var value = SkyCoreApi.fieldSnapshotJson(h.getLevel(), pos);
        h.assertTrue(value != null, "Explicitly loaded field fixture must be queryable");
        return JsonParser.parseString(value).getAsJsonObject();
    }
    static JsonObject machine(ServerPlayer player, FieldMachineBlockEntity entity) {
        for (var value : snapshot(player).getAsJsonArray("machines")) {
            var object = value.getAsJsonObject();
            if (object.get("machine_id").getAsString().equals(entity.machineId().toString())) return object;
        }
        throw new AssertionError("Owned machine absent from read-only snapshot");
    }
    static FieldMachineBlockEntity place(GameTestHelper h, ServerPlayer player, BlockPos pos, Block block) {
        h.getLevel().getChunk(pos);
        h.getLevel().setBlock(pos, block.defaultBlockState(), 2 | 16);
        block.setPlacedBy(h.getLevel(), pos, block.defaultBlockState(), player, new ItemStack(block));
        return (FieldMachineBlockEntity)h.getLevel().getBlockEntity(pos);
    }
    static void use(GameTestHelper h, ServerPlayer player, BlockPos pos) {
        var hit = new BlockHitResult(pos.getCenter(), Direction.UP, pos, false);
        player.gameMode.useItemOn(player, h.getLevel(), player.getMainHandItem(), InteractionHand.MAIN_HAND, hit);
    }
    static int initialize(GameTestHelper h, ServerPlayer player, BlockPos pos) {
        h.getLevel().getChunk(pos);
        try {
            return h.getLevel().getServer().getCommands().getDispatcher().execute(
                "skycore shelter initialize " + player.getGameProfile().getName() + " "
                + h.getLevel().dimension().location() + " " + pos.getX() + " " + pos.getY() + " " + pos.getZ(),
                h.getLevel().getServer().createCommandSourceStack().withSuppressedOutput());
        } catch (Exception exception) { throw new IllegalStateException(exception); }
    }

    @GameTest(template = "empty", batch = "pack_entropy_production", timeoutTicks = 1000)
    public static void actualDualOutputsAndIndependentTeamTasks(GameTestHelper h) {
        var owner = PackIntegrationTests.player(h);
        var other = PackIntegrationTests.player(h);
        h.assertTrue(SkyCoreApi.entropyRuntimeReady(owner), "Published entropy backend is ready");
        var progress = TeamProgressData.get(h.getLevel().getServer());
        for (var milestone : Milestone.values()) {
            progress.grant(TeamAccess.team(owner).orElseThrow(), milestone);
            progress.grant(TeamAccess.team(other).orElseThrow(), milestone);
            if (milestone == Milestone.MINERALS_REFINED) break;
        }
        var file = ServerQuestFile.INSTANCE;
        var bridge = FTBQuestsKubeJSWrapper.INSTANCE;
        var ids = PackIntegrationTests.fixture(h).getAsJsonObject("task_ids");
        var produced = file.getTask(Long.parseLong(ids.get("entropy_world_fuel_produced").getAsString(), 16));
        var supplied = file.getTask(Long.parseLong(ids.get("entropy_world_fuel_supplied").getAsString(), 16));
        for (var p : new ServerPlayer[]{owner, other}) {
            for (var quest : produced.getQuest().getChapter().getQuests()) if (!quest.hasDependencies()) {
                for (var task : quest.getTasks()) if (!(task instanceof dev.ftb.mods.ftbquests.quest.task.CustomTask))
                    bridge.getServerDataFromPlayer(p).complete(String.format("%016X", task.getId()));
            }
        }
        var pos = h.absolutePos(new BlockPos(3, 2, 3));
        h.getLevel().setBlock(pos, CoreContent.STONE_WORKBENCH.get().defaultBlockState(), 2 | 16);
        var table = (WorkbenchBlockEntity)h.getLevel().getBlockEntity(pos);
        table.bind(TeamAccess.team(owner).orElseThrow());
        table.setItem(0, new ItemStack(CoreContent.MINERAL_RESIDUE.get(), 4));
        table.setItem(1, new ItemStack(CoreContent.STONE_FRAGMENT.get(), 4));
        table.setItem(2, new ItemStack(Items.QUARTZ)); table.setItem(3, new ItemStack(Items.REDSTONE));
        table.setItem(4, new ItemStack(CoreContent.PRIMORDIAL_FUEL.get()));
        table.setItem(5, new ItemStack(EntropyContent.WORLD_FUEL.get(), 64));
        table.setItem(6, new ItemStack(EntropyContent.ANTI_ENTROPY_STONE.get(), 63));
        var shelter = h.absolutePos(new BlockPos(6, 2, 6));
        h.assertValueEqual(initialize(h, other, shelter), 1, "Real admin initialization for other team");
        h.startSequence().thenIdle(210).thenExecute(() -> {
            h.assertValueEqual(table.getItem(0).getCount(), 4, "Fuel-side blockage preserves inputs");
            h.assertValueEqual(table.getItem(4).getCount(), 1, "Fuel-side blockage preserves heat");
            h.assertFalse(SkyCoreApi.hasEntropyEvidence(owner, PRODUCED), "Blocked recipe has no evidence");
            table.setItem(5, new ItemStack(EntropyContent.WORLD_FUEL.get(), 63));
            table.setItem(6, new ItemStack(EntropyContent.ANTI_ENTROPY_STONE.get(), 64));
        }).thenIdle(210).thenExecute(() -> {
            h.assertValueEqual(table.getItem(0).getCount(), 4, "Stone-side blockage preserves inputs");
            h.assertValueEqual(table.getItem(4).getCount(), 1, "Stone-side blockage preserves heat");
            h.assertFalse(SkyCoreApi.hasEntropyEvidence(owner, PRODUCED), "Other blocked output also has no evidence");
            table.setItem(5, ItemStack.EMPTY); table.setItem(6, ItemStack.EMPTY);
        }).thenWaitUntil(() -> h.assertTrue(SkyCoreApi.hasEntropyEvidence(owner, PRODUCED), "Real KubeJS recipe committed both outputs"))
        .thenExecute(() -> {
            h.assertValueEqual(table.getItem(5).getCount(), 1, "One world fuel");
            h.assertValueEqual(table.getItem(6).getCount(), 1, "One anti-entropy stone");
            for (int slot = 0; slot < 5; slot++) h.assertTrue(table.getItem(slot).isEmpty(), "Consume each input/heat exactly once");
            h.assertFalse(SkyCoreApi.hasEntropyEvidence(owner, SUPPLIED), "Production is not supply");
            // Give the actual committed fuel to B: legitimate supply must not imply production.
            other.setItemInHand(InteractionHand.MAIN_HAND, table.removeItem(5, 1));
            use(h, other, shelter);
            h.assertTrue(other.getMainHandItem().isEmpty(), "Actual interaction deducts one fuel");
            h.assertTrue(SkyCoreApi.hasEntropyEvidence(other, SUPPLIED), "Other team has real supply evidence");
            h.assertFalse(SkyCoreApi.hasEntropyEvidence(other, PRODUCED), "Receiving fuel does not manufacture production");
        }).thenIdle(140).thenExecute(() -> {
            var a = file.getOrCreateTeamData(owner); var b = file.getOrCreateTeamData(other);
            h.assertTrue(a.isCompleted(produced), "Real Rhino mirrors A's production task");
            h.assertFalse(a.isCompleted(supplied), "A's supply remains incomplete");
            h.assertFalse(b.isCompleted(produced), "B's production remains incomplete");
            h.assertTrue(b.isCompleted(supplied), "Real Rhino mirrors B's supply task");
            a.mergeData(b); b.mergeData(a);
        }).thenIdle(140).thenExecute(() -> {
            var a = file.getOrCreateTeamData(owner); var b = file.getOrCreateTeamData(other);
            h.assertTrue(a.isCompleted(produced) && !a.isCompleted(supplied), "Merged foreign supply is cleared");
            h.assertTrue(!b.isCompleted(produced) && b.isCompleted(supplied), "Merged foreign production is cleared");
            h.getLevel().setBlock(shelter, Blocks.AIR.defaultBlockState(), 2 | 16);
            System.out.println("SKYPACK_ENTROPY_PRODUCTION_PASS");
        }).thenSucceed();
    }

    @GameTest(template = "empty", batch = "pack_entropy_ranges", timeoutTicks = 100)
    public static void negativeChunkBoundariesOverlapRemovalAndCrossTeamActions(GameTestHelper h) {
        var owner = PackIntegrationTests.player(h); var other = PackIntegrationTests.player(h);
        var pos = new BlockPos(-8190, 100, -8190);
        h.assertValueEqual(initialize(h, owner, pos), 1, "Initialize loaded negative-coordinate shelter");
        var first = (FieldMachineBlockEntity)h.getLevel().getBlockEntity(pos);
        int x = (pos.getX() >> 4) << 4, z = (pos.getZ() >> 4) << 4;
        for (var target : new BlockPos[]{new BlockPos(x, h.getLevel().getMinBuildHeight(), z),
                new BlockPos(x+15, h.getLevel().getMaxBuildHeight()-1, z+15), new BlockPos(x-1,100,z)}) h.getLevel().getChunk(target);
        h.assertTrue(field(h,new BlockPos(x,h.getLevel().getMinBuildHeight(),z)).get("protected").getAsBoolean(), "Base minimum corner");
        h.assertTrue(field(h,new BlockPos(x+15,h.getLevel().getMaxBuildHeight()-1,z+15)).get("protected").getAsBoolean(), "Base full height");
        h.assertFalse(field(h,new BlockPos(x-1,100,z)).get("protected").getAsBoolean(), "One block outside is unprotected");
        other.setItemInHand(InteractionHand.MAIN_HAND,new ItemStack(EntropyContent.WORLD_FUEL.get())); use(h,other,pos);
        h.assertValueEqual(other.getMainHandItem().getCount(),1,"Foreign fuel rejected without loss");
        owner.setItemInHand(InteractionHand.MAIN_HAND,new ItemStack(EntropyContent.WORLD_FUEL.get())); use(h,owner,pos);
        h.getLevel().getChunk(pos.west(16));
        h.assertTrue(field(h,pos.west(16)).get("protected").getAsBoolean(),"Real supply expands to adjacent chunk");
        h.assertValueEqual(machine(owner,first).get("remaining_fuel_ticks").getAsLong(),1200L,"Default full fuel accepted");
        h.assertValueEqual(initialize(h,owner,pos),1,"Same-position initialization is idempotent");
        var second=place(h,owner,pos.above(),EntropyContent.ANTI_ENTROPY_FIELD.get());
        h.assertFalse(first.machineId().equals(second.machineId()),"Unique overlapping machine IDs");
        h.getLevel().setBlock(pos,Blocks.AIR.defaultBlockState(),2|16);
        h.assertTrue(field(h,pos).get("protected").getAsBoolean(),"Other base contribution remains");
        h.assertFalse(field(h,pos.west(16)).get("protected").getAsBoolean(),"Removed expansion withdrawn");
        var breaking=new BlockEvent.BreakEvent(h.getLevel(),pos.above(),second.getBlockState(),owner);NeoForge.EVENT_BUS.post(breaking);
        h.assertFalse(owner.isCreative(), "Mining fixture must use survival, not the documented creative-admin exception");
        h.assertTrue(breaking.isCanceled(),"Normal mining denied even to owner");
        h.assertTrue(second.getBlockState().getPistonPushReaction()==net.minecraft.world.level.material.PushReaction.BLOCK,"Piston blocked");
        var danger=place(h,owner,pos.above(2),EntropyContent.ENTROPY_FIELD.get());
        owner.setItemInHand(InteractionHand.MAIN_HAND,ItemStack.EMPTY);owner.setItemInHand(InteractionHand.OFF_HAND,new ItemStack(Items.SHIELD));owner.setShiftKeyDown(true);
        use(h,owner,pos.above(2));h.assertTrue(machine(owner,danger).get("enabled").getAsBoolean(),"Empty main hand plus offhand shield toggles once");
        h.assertFalse(field(h,pos).get("hazardous").getAsBoolean(),"Shelter takes precedence");
        other.setItemInHand(InteractionHand.MAIN_HAND,ItemStack.EMPTY);other.setShiftKeyDown(true);use(h,other,pos.above(2));
        h.assertTrue(machine(owner,danger).get("enabled").getAsBoolean(),"Foreign toggle denied");
        h.getLevel().setBlock(pos.above(),Blocks.AIR.defaultBlockState(),2|16);
        h.assertTrue(field(h,pos).get("hazardous").getAsBoolean(),"Removing last shelter exposes enabled entropy");
        h.getLevel().setBlock(pos.above(2),Blocks.AIR.defaultBlockState(),2|16);
        System.out.println("SKYPACK_ENTROPY_RANGES_PASS");h.succeed();
    }

    @GameTest(template = "empty", batch = "pack_entropy_clock", timeoutTicks = 1500)
    public static void onlineFuelExpiresAndOfflineTeamFreezes(GameTestHelper h) {
        var owner=PackIntegrationTests.player(h);var offline=PackIntegrationTests.player(h);
        var pos=new BlockPos(-16382,100,-16382);var pos2=pos.east(64);
        h.assertValueEqual(initialize(h,owner,pos),1,"Online shelter initialized");h.assertValueEqual(initialize(h,offline,pos2),1,"Offline shelter initialized");
        var a=(FieldMachineBlockEntity)h.getLevel().getBlockEntity(pos);var b=(FieldMachineBlockEntity)h.getLevel().getBlockEntity(pos2);
        for(var p:new ServerPlayer[]{owner,offline})p.setItemInHand(InteractionHand.MAIN_HAND,new ItemStack(EntropyContent.WORLD_FUEL.get()));
        use(h,owner,pos);use(h,offline,pos2);
        h.getLevel().getServer().getPlayerList().remove(offline);
        h.startSequence().thenIdle(60).thenExecute(()->{
            h.assertValueEqual(machine(offline,b).get("remaining_fuel_ticks").getAsLong(),1200L,"Whole-team offline freezes fuel exactly");
            h.assertTrue(machine(owner,a).get("remaining_fuel_ticks").getAsLong()<=1141,"Online machine spends at most once per server tick");
        }).thenIdle(1150).thenExecute(()->{
            h.assertValueEqual(machine(owner,a).get("remaining_fuel_ticks").getAsLong(),0L,"Default 1200-tick fuel exhausts without underflow");
            h.assertValueEqual(machine(owner,a).get("radius_chunks").getAsInt(),0,"Exhaustion preserves base radius");
            h.assertValueEqual(machine(offline,b).get("remaining_fuel_ticks").getAsLong(),1200L,"Other teams cannot consume offline reserve");
            h.assertValueEqual(machine(offline,b).get("radius_chunks").getAsInt(),1,"Offline expanded coverage remains");
            h.getLevel().setBlock(pos,Blocks.AIR.defaultBlockState(),2|16);h.getLevel().setBlock(pos2,Blocks.AIR.defaultBlockState(),2|16);
            System.out.println("SKYPACK_ENTROPY_CLOCK_PASS");
        }).thenSucceed();
    }
}
