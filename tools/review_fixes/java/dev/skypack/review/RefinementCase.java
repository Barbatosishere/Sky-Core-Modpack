package dev.skypack.review;

import com.google.gson.*;
import dev.skycore.CoreContent;
import dev.skycore.entropy.EntropyContent;
import dev.skycore.journey.*;
import dev.skycore.logic.WorldFuelCycle;
import dev.skycore.progress.*;
import dev.skycore.worldfuel.*;
import java.util.*;
import net.minecraft.core.*;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.*;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.GameRules;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.entity.*;
import net.minecraft.world.phys.*;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityJoinLevelEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

/** Counts real ItemEntity ticks; never calls a core tick method or injects raw progress. */
final class RefinementCase extends ReviewQa.Case {
    static final BlockPos MACHINE = new BlockPos(8, 100, 5);
    static final BlockPos DROPPER = new BlockPos(12, 101, 12);
    static final BlockPos HOPPER = new BlockPos(12, 99, 13);
    static final BlockPos LOCK = HOPPER.east();
    static final BlockPos NORMAL = new BlockPos(10, 100, 13);
    static final BlockPos INVERTED = new BlockPos(14, 100, 13);
    ServerPlayer player, other;
    ServerLevel level;
    WorldRestorerBlockEntity machine;
    ItemEntity raw;
    int eligible, streak, maxStreak, lastBeforeProgress, observedRawTicks;
    long pulseUntil, rawSpawnTick, collectionStart;
    boolean awaitingRaw, seenRain, seenThunder;
    final JsonArray batches = new JsonArray();
    RefinementCase(MinecraftServer server) { super(server, "refinement"); }
    static void registerObservers() {
        NeoForge.EVENT_BUS.addListener(EventPriority.LOWEST, RefinementCase::joined);
        NeoForge.EVENT_BUS.addListener(EventPriority.LOWEST, RefinementCase::beforeItem);
    }
    static void joined(EntityJoinLevelEvent event) {
        if (!(ReviewQa.current instanceof RefinementCase run) || !run.awaitingRaw || event.loadedFromDisk()
                || !(event.getEntity() instanceof ItemEntity item) || item.level() != run.level
                || !item.getItem().is(CoreContent.CRUDE_WORLD_FUEL.get()) || item.distanceToSqr(DROPPER.getCenter()) > 16) return;
        ReviewQa.require(run.raw == null, "More than one raw item entity spawned for a single dropper pulse");
        ReviewQa.require(item.getItem().getCount() == 1, "Dropper must emit exactly one raw fuel");
        ReviewQa.require(ReviewQa.team(run.player).equals(item.getItem().get(CoreContent.WORLD_FUEL_OWNER.get())), "Native dropper failed to assign team provenance");
        ReviewQa.require(item.getItem().getOrDefault(CoreContent.WORLD_FUEL_PROGRESS.get(), 0) == 0, "Fixture did not start from zero progress");
        run.raw = item; run.rawSpawnTick = run.age;
        item.setNoGravity(true); item.setPickUpDelay(32767);
        item.setPos(HOPPER.getX() + 0.5, HOPPER.getY() + 1.2, HOPPER.getZ() + 0.5);
        item.setDeltaMovement(Vec3.ZERO);
    }
    static void beforeItem(EntityTickEvent.Pre event) {
        if (!(ReviewQa.current instanceof RefinementCase run) || event.getEntity() != run.raw || !run.raw.isAlive()) return;
        run.lastBeforeProgress = run.raw.getItem().getOrDefault(CoreContent.WORLD_FUEL_PROGRESS.get(), 0);
        run.observedRawTicks++;
        if (WorldFuelDaylight.phase(run.level, run.raw.blockPosition()) == WorldFuelCycle.Phase.DAY) {
            run.eligible++; run.streak++; run.maxStreak = Math.max(run.maxStreak, run.streak);
        } else run.streak = 0;
    }
    @Override void start() {
        ReviewQa.require(WorldFuelCycle.REFINEMENT_TICKS == 4800, "The 0.1.4 duration must stay at 4800");
        player = actor().player; other = actor().player;
        ReviewQa.seed(player, JourneyMilestone.FLIGHT);
        ReviewQa.require(JourneyWorlds.enter(player, "sky") == 1 && JourneyWorlds.enter(other, "sky") == 1, "Fixture failed to enter distinct team skies");
        level = player.serverLevel();
        ReviewQa.require(level != other.serverLevel(), "Weather isolation fixture has only one world");
        server.overworld().getGameRules().getRule(GameRules.RULE_DAYLIGHT).set(false, server);
        server.overworld().setDayTime(6000);
        for (BlockPos p : BlockPos.betweenClosed(new BlockPos(4, 99, 3), new BlockPos(16, 99, 16))) level.setBlock(p, Blocks.STONE.defaultBlockState(), 3);
        for (BlockPos p : BlockPos.betweenClosed(new BlockPos(4, 100, 3), new BlockPos(16, 105, 16))) level.setBlock(p, Blocks.AIR.defaultBlockState(), 3);
        level.setBlock(MACHINE, JourneyContent.RESTORER.get().defaultBlockState(), 3);
        machine = (WorldRestorerBlockEntity) level.getBlockEntity(MACHINE); machine.bind(ReviewQa.team(player));
        machine.setItem(1, new ItemStack(EntropyContent.WORLD_FUEL.get(), 64));
        machine.setItem(0, new ItemStack(JourneyContent.CORES.get(JourneyAction.RAIN).get()));
        level.setBlock(DROPPER, Blocks.DROPPER.defaultBlockState().setValue(DropperBlock.FACING, Direction.SOUTH), 3);
        var dropper = (DispenserBlockEntity) level.getBlockEntity(DROPPER);
        dropper.getPersistentData().putUUID(WorldFuelEvents.OWNER, ReviewQa.team(player));
        dropper.setItem(0, new ItemStack(CoreContent.CRUDE_WORLD_FUEL.get(), 2));
        level.setBlock(HOPPER, Blocks.HOPPER.defaultBlockState().setValue(HopperBlock.FACING, Direction.DOWN), 3);
        level.setBlock(LOCK, Blocks.REDSTONE_BLOCK.defaultBlockState(), 3);
        level.setBlock(NORMAL, Blocks.DAYLIGHT_DETECTOR.defaultBlockState(), 3);
        level.setBlock(INVERTED, Blocks.DAYLIGHT_DETECTOR.defaultBlockState().setValue(DaylightDetectorBlock.INVERTED, true), 3);
        observe("rain_ritual_started");
    }
    void pulse() {
        ReviewQa.require(raw == null, "Previous batch was not cleared");
        eligible = streak = maxStreak = lastBeforeProgress = observedRawTicks = 0;
        awaitingRaw = true;
        level.setBlock(LOCK, Blocks.REDSTONE_BLOCK.defaultBlockState(), 3);
        level.setBlock(DROPPER.above(), Blocks.REDSTONE_BLOCK.defaultBlockState(), 3);
        pulseUntil = age + 8;
    }
    int fuelEntities() {
        return level.getEntitiesOfClass(ItemEntity.class, new AABB(HOPPER).inflate(3), e -> e.getItem().is(EntropyContent.WORLD_FUEL.get()))
                .stream().mapToInt(e -> e.getItem().getCount()).sum();
    }
    int collected() { return ((HopperBlockEntity) level.getBlockEntity(HOPPER)).countItem(EntropyContent.WORLD_FUEL.get()); }
    @Override void tick() {
        ReviewQa.require(age < 72000, "Weather/refinement did not finish within the fixed 72000-tick QA budget");
        if (pulseUntil > 0 && age >= pulseUntil) { level.setBlock(DROPPER.above(), Blocks.AIR.defaultBlockState(), 3); pulseUntil = 0; }
        if (machine.getItem(1).getCount() < 16) machine.setItem(1, new ItemStack(EntropyContent.WORLD_FUEL.get(), 64));
        ReviewQa.require(!other.serverLevel().isRaining() && !other.serverLevel().isThundering(), "Weather leaked into the second team's dry sky");
        var state = JourneyWorldData.get(server).state(ReviewQa.team(player));
        if (age > 60) ReviewQa.require(state != null && state.enabled && state.fuel > 0 && state.starvation == 0, "Refinement succeeded only because facilities lost supply");
        seenRain |= level.isRaining(); seenThunder |= level.isThundering();
        if (raw != null && raw.isAlive()) {
            raw.setNoGravity(true); raw.setDeltaMovement(Vec3.ZERO);
            raw.setPos(HOPPER.getX() + 0.5, HOPPER.getY() + 1.2, HOPPER.getZ() + 0.5);
            ReviewQa.require(eligible < 4800, "Raw fuel remains after all 4800 eligible ticks");
            ReviewQa.require(fuelEntities() == 0 && collected() == 0, "Fuel produced before 4800 eligible native ticks");
        }
        if (age % 1000 == 0) observe("sample");
        var teams = TeamProgressData.get(server);
        if (stage == 0 && teams.has(ReviewQa.team(player), JourneyMilestone.RAIN.id()) && level.isRaining()) {
            pulse(); next(1);
        } else if (stage == 1 || stage == 4) {
            if (raw == null || raw.isAlive()) return;
            ReviewQa.require(eligible == 4800 && lastBeforeProgress == 4799, "Native refinement duration changed: eligible=" + eligible + " previous=" + lastBeforeProgress);
            ReviewQa.require(maxStreak >= 4800, "No uninterrupted 4800-tick clear-day window was available");
            ReviewQa.require(fuelEntities() == 1 && collected() == 0, "Expected one completed world fuel before collection");
            ReviewQa.require(level.getBlockState(INVERTED).getValue(DaylightDetectorBlock.POWER) == 0, "Native inverted daylight detector never reached zero");
            var batch = new JsonObject(); batch.addProperty("after", stage == 1 ? "rain" : "storm");
            batch.addProperty("eligible_day_ticks", eligible); batch.addProperty("native_previous_progress", lastBeforeProgress);
            batch.addProperty("longest_continuous_day_window", maxStreak); batch.addProperty("spawn_at_case_tick", rawSpawnTick);
            batch.addProperty("completed_at_case_tick", age); batch.addProperty("seen_rain", seenRain); batch.addProperty("seen_thunder", seenThunder);
            batch.addProperty("inverted_detector", level.getBlockState(INVERTED).getValue(DaylightDetectorBlock.POWER));
            batches.add(batch);
            level.setBlock(LOCK, Blocks.AIR.defaultBlockState(), 3); collectionStart = age; next(stage == 1 ? 2 : 5);
        } else if (stage == 2 || stage == 5) {
            if (collected() != 1) { ReviewQa.require(age - collectionStart < 100, "Actual hopper did not collect the completed fuel"); return; }
            ReviewQa.require(fuelEntities() == 0, "Duplicate world fuel remains after hopper collection");
            var dropper = (DispenserBlockEntity) level.getBlockEntity(DROPPER);
            ReviewQa.require(dropper.countItem(CoreContent.CRUDE_WORLD_FUEL.get()) == (stage == 2 ? 1 : 0), "Dropper material accounting differs");
            raw = null; awaitingRaw = false;
            if (stage == 5) { finish(true, "Rain and storm each retain a real clear window: 4800 eligible ticks, one native dropper input and one hopper output per batch"); return; }
            ((HopperBlockEntity) level.getBlockEntity(HOPPER)).clearContent();
            machine.setItem(2, ItemStack.EMPTY); machine.setItem(3, ItemStack.EMPTY);
            machine.setItem(0, new ItemStack(JourneyContent.CORES.get(JourneyAction.STORM).get()));
            seenThunder = false; next(3);
        } else if (stage == 3 && teams.has(ReviewQa.team(player), JourneyMilestone.STORM.id()) && level.isThundering()) {
            pulse(); next(4);
        }
    }
    @Override JsonObject snapshot() {
        var result = super.snapshot(); result.add("completed_batches", batches.deepCopy());
        result.addProperty("eligible_day_ticks", eligible); result.addProperty("longest_day_window", maxStreak);
        result.addProperty("observed_native_raw_ticks", observedRawTicks);
        result.addProperty("seen_rain", seenRain); result.addProperty("seen_thunder", seenThunder);
        if (level != null) {
            result.addProperty("raining", level.isRaining()); result.addProperty("thundering", level.isThundering());
            if (raw != null) result.addProperty("raw_progress", raw.getItem().getOrDefault(CoreContent.WORLD_FUEL_PROGRESS.get(), 0));
        }
        return result;
    }
}
