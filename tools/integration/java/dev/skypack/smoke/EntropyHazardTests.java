package dev.skypack.smoke;

import dev.skycore.entropy.EntropyConfig;
import dev.skycore.entropy.EntropyContent;
import dev.skycore.entropy.EntropyRuntime;
import dev.skycore.entropy.EntropySavedData;
import dev.skycore.journey.JourneyWorlds;
import dev.skycore.progress.JourneyMilestone;
import dev.skycore.progress.Milestone;
import dev.skycore.progress.TeamAccess;
import dev.skycore.progress.TeamProgressData;
import java.lang.reflect.*;
import java.util.*;
import net.minecraft.core.BlockPos;
import net.minecraft.gametest.framework.*;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.level.TicketType;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.gametest.GameTestHolder;
import net.neoforged.neoforge.gametest.PrefixGameTestTemplate;

/** Release-JAR observations in the full pack. Never part of a production mod. */
@GameTestHolder("skypack_smoke")
@PrefixGameTestTemplate(false)
public final class EntropyHazardTests {
    static final class DamageTrace {
        final ServerPlayer player;
        DamageTrace(ServerPlayer player) { this.player = player; }
        @net.neoforged.bus.api.SubscribeEvent(priority = net.neoforged.bus.api.EventPriority.LOWEST)
        public void invulnerability(net.neoforged.neoforge.event.entity.EntityInvulnerabilityCheckEvent event) {
            if (event.getEntity() == player) System.out.println("SKYPACK_DAMAGE_TRACE source=" + event.getSource().getMsgId()
                + " originallyInvulnerable=" + event.getOriginalInvulnerability() + " finalInvulnerable=" + event.isInvulnerable());
        }
        @net.neoforged.bus.api.SubscribeEvent(priority = net.neoforged.bus.api.EventPriority.LOWEST, receiveCanceled = true)
        public void incoming(net.neoforged.neoforge.event.entity.living.LivingIncomingDamageEvent event) {
            if (event.getEntity() == player) System.out.println("SKYPACK_DAMAGE_TRACE source=" + event.getSource().getMsgId()
                + " original=" + event.getOriginalAmount() + " amount=" + event.getAmount() + " canceled=" + event.isCanceled());
        }
    }
    static Object read(Object target, String name) {
        try {
            Field field = target.getClass().getDeclaredField(name);
            field.setAccessible(true);
            return field.get(target);
        } catch (ReflectiveOperationException failure) { throw new IllegalStateException(failure); }
    }
    static Object call(Object target, String name, Class<?>[] types, Object... args) {
        try {
            Method method = target.getClass().getDeclaredMethod(name, types);
            method.setAccessible(true);
            return method.invoke(target, args);
        } catch (ReflectiveOperationException failure) { throw new IllegalStateException(failure); }
    }
    static Object installed() {
        try {
            Field field = EntropyRuntime.class.getDeclaredField("backend");
            field.setAccessible(true);
            return Objects.requireNonNull(field.get(null));
        } catch (ReflectiveOperationException failure) { throw new IllegalStateException(failure); }
    }
    static void cleanup(GameTestHelper h, Runnable action) {
        h.testInfo.addListener(new GameTestListener() {
            boolean cleaned;
            void finish() { if (!cleaned) { cleaned = true; action.run(); } }
            @Override public void testStructureLoaded(GameTestInfo info) {}
            @Override public void testPassed(GameTestInfo info, GameTestRunner runner) { finish(); }
            @Override public void testFailed(GameTestInfo info, GameTestRunner runner) { finish(); }
            @Override public void testAddedForRerun(GameTestInfo oldInfo, GameTestInfo newInfo, GameTestRunner runner) { finish(); }
        });
    }
    static ServerPlayer player(GameTestHelper h) {
        var player = PackIntegrationTests.player(h);
        // The legacy FTB/display fixture deliberately sets Entity.invulnerable.
        // Damage tests must use a normal vulnerable survival player instead.
        player.setInvulnerable(false);
        h.assertFalse(player.isInvulnerable(), "Damage fixture cannot inherit display-test invulnerability");
        var connection = player.connection.getConnection();
        // Include the normal server network tick, which expires spawn invulnerability.
        player.server.getConnection().getConnections().add(connection);
        player.setNoGravity(true);
        player.getFoodData().setFoodLevel(16);
        cleanup(h, () -> {
            player.server.getConnection().getConnections().remove(connection);
            connection.disconnect(net.minecraft.network.chat.Component.literal("QA complete"));
        });
        h.onEachTick(() -> {
            if (player.server.getPlayerList().getPlayers().contains(player)) player.serverLevel().getChunkSource().move(player);
        });
        return player;
    }
    static void natural(GameTestHelper h, List<String> dimensions) {
        var previous = List.copyOf(EntropyConfig.NATURAL_DIMENSIONS.get());
        EntropyConfig.NATURAL_DIMENSIONS.set(dimensions);
        cleanup(h, () -> EntropyConfig.NATURAL_DIMENSIONS.set(previous));
    }
    static void halo(GameTestHelper h, ServerLevel level, BlockPos center) {
        var chunk = new ChunkPos(center);
        level.getChunkSource().addRegionTicket(TicketType.FORCED, chunk, 2, chunk);
        cleanup(h, () -> level.getChunkSource().removeRegionTicket(TicketType.FORCED, chunk, 2, chunk));
        for (int x = -1; x <= 1; x++) for (int z = -1; z <= 1; z++) level.getChunk(chunk.x + x, chunk.z + z);
    }
    static boolean area(Object backend, ServerLevel level, BlockPos pos) {
        return (boolean)call(backend, "blastAreaLoaded", new Class<?>[]{ServerLevel.class, BlockPos.class, float.class}, level, pos, 4F);
    }
    static void blast(Object backend, ServerLevel level, BlockPos pos) {
        call(backend, "explode", new Class<?>[]{ServerLevel.class, BlockPos.class, float.class}, level, pos, 4F);
    }

    @GameTest(template = "empty", batch = "pack_entropy_blast", timeoutTicks = 250)
    public static void releaseEntropyBlastHonorsWarningAndShelterInFullPack(GameTestHelper h) {
        var level = h.getLevel(); var player = player(h); var backend = installed();
        var trace = new DamageTrace(player); net.neoforged.neoforge.common.NeoForge.EVENT_BUS.register(trace);
        cleanup(h, () -> net.neoforged.neoforge.common.NeoForge.EVENT_BUS.unregister(trace));
        natural(h, List.of(level.dimension().location().toString()));
        var safe = new BlockPos(262184, 100, 262152);
        level.getChunk(safe);
        var shelter = EntropyIntegrationTests.place(h, player, safe, EntropyContent.ANTI_ENTROPY_FIELD.get());
        cleanup(h, () -> level.setBlock(safe, Blocks.AIR.defaultBlockState(), 2 | 16));
        var center = new BlockPos(((safe.getX() >> 4) << 4) - 1, 102, safe.getZ());
        halo(h, level, center);
        var protectedGlass = center.east(); var ordinary = center.west(); var stone = center.north();
        for (var pos : BlockPos.betweenClosed(center.offset(-3, 1, -1), center.offset(-1, 4, 1))) level.setBlock(pos, Blocks.AIR.defaultBlockState(), 2 | 16);
        level.setBlock(center, Blocks.AIR.defaultBlockState(), 2 | 16);
        level.setBlock(protectedGlass, Blocks.GLASS.defaultBlockState(), 2 | 16);
        level.setBlock(ordinary, Blocks.GLASS.defaultBlockState(), 2 | 16);
        level.setBlock(stone, EntropyContent.ANTI_ENTROPY_STONE.get().defaultBlockState(), 2 | 16);
        player.setPos(center.getCenter().add(-2, 1.5, 0)); player.setHealth(20); player.invulnerableTime = 0;
        h.assertTrue(level.noCollision(player), "Clear, unprotected survival blast fixture");
        h.assertFalse(EntropyIntegrationTests.field(h, player.blockPosition()).get("protected").getAsBoolean(), "Player is outside shelter");
        h.startSequence().thenIdle(85).thenExecute(() -> {
            System.out.println("SKYPACK_BLAST_DIAG before-warning health=" + player.getHealth() + " creative=" + player.isCreative()
                + " coreTicks=" + read(backend, "ticks") + " abilityInvulnerable=" + player.getAbilities().invulnerable
                + " spawnInvulnerability=" + read(player, "spawnInvulnerableTime") + " connected=" + player.connection.getConnection().isConnected()
                + " field=" + dev.skycore.api.SkyCoreApi.fieldSnapshotJson(level, player.blockPosition()) + " exposure=" + read(backend, "exposures"));
            h.assertValueEqual(player.getHealth(), 20F, "No unrelated damage during warning");
            h.assertTrue(area(backend, level, center), "All blast chunks explicitly loaded by QA");
            blast(backend, level, center);
            h.assertValueEqual(player.getHealth(), 20F, "Entropy blast cannot damage a warning-stage player");
            h.assertTrue(level.getBlockState(ordinary).isAir(), "Same real entropy blast destroys ordinary glass");
            h.assertTrue(level.getBlockState(protectedGlass).is(Blocks.GLASS), "Sheltered glass survives across the boundary");
            h.assertTrue(level.getBlockState(stone).is(EntropyContent.ANTI_ENTROPY_STONE.get()), "Anti-entropy stone survives real entropy blast");
            player.setDeltaMovement(Vec3.ZERO); player.setPos(center.getCenter().add(-2, 1.5, 0));
        }).thenIdle(30).thenExecute(() -> {
            System.out.println("SKYPACK_BLAST_DIAG after-warning health=" + player.getHealth() + " creative=" + player.isCreative()
                + " coreTicks=" + read(backend, "ticks") + " abilityInvulnerable=" + player.getAbilities().invulnerable
                + " spawnInvulnerability=" + read(player, "spawnInvulnerableTime") + " field="
                + dev.skycore.api.SkyCoreApi.fieldSnapshotJson(level, player.blockPosition()) + " exposure=" + read(backend, "exposures"));
            float before = player.getHealth(); h.assertTrue(before < 20, "Exposure starts after warning expires");
            player.invulnerableTime = 0; blast(backend, level, center);
            h.assertTrue(player.getHealth() < before, "Direct entropy blast damage applies after warning");
            System.out.println("SKYPACK_ENTROPY_BLAST_PASS");
        }).thenSucceed();
    }

    @GameTest(template = "empty", batch = "pack_entropy_default_budget", timeoutTicks = 4900)
    public static void defaultBudgetFairnessAcrossFullPackDimensions(GameTestHelper h) {
        var overworld = h.getLevel(); var server = overworld.getServer();
        int dimensionCount = 0; for (var ignored : server.getAllLevels()) dimensionCount++;
        h.assertTrue(dimensionCount > 3, "Exercise the full pack's additional dimensions");
        var first = player(h); var second = player(h);
        first.setGameMode(net.minecraft.world.level.GameType.CREATIVE); second.setGameMode(net.minecraft.world.level.GameType.CREATIVE);
        // Since 0.2.0 the core redirects travel into the shared Nether to the team's own
        // Nether, which opens at STORM. Unlock it and enter through the shipped path.
        var progress = TeamProgressData.get(server); var secondTeam = TeamAccess.team(second).orElseThrow();
        for (var milestone : Milestone.values()) progress.grant(secondTeam, milestone);
        for (var milestone : List.of(JourneyMilestone.FLIGHT, JourneyMilestone.RAIN, JourneyMilestone.STORM)) progress.grantJourney(secondTeam, milestone);
        h.assertTrue(progress.has(secondTeam, JourneyMilestone.STORM.id()), "Second team unlocks its own Nether");
        h.assertValueEqual(JourneyWorlds.enter(second, "nether"), 1, "Second player enters the team Nether");
        var nether = second.serverLevel();
        h.assertTrue(JourneyWorlds.slot(nether.dimension()) >= 0 && nether.dimension().location().getPath().endsWith("/nether")
            && JourneyWorlds.owned(second, nether), "Second dimension is the team's own Nether: " + nether.dimension().location());
        var center = new BlockPos(524296, 200, 524296);
        for (var level : List.of(overworld, nether)) halo(h, level, center);
        first.teleportTo(overworld, center.getX() + .5, 200.5, center.getZ() + .5, 0, 0);
        second.teleportTo(nether, center.getX() + .5, 200.5, center.getZ() + .5, 0, 0);
        h.assertTrue(first.serverLevel() == overworld && second.serverLevel() == nether, "Players stay in their assigned dimensions: "
            + first.serverLevel().dimension().location() + " / " + second.serverLevel().dimension().location());
        natural(h, List.of(overworld.dimension().location().toString(), nether.dimension().location().toString()));
        h.assertValueEqual(EntropyConfig.EXPLOSION_INTERVAL_TICKS.get(), 1200, "Keep default period");
        h.assertValueEqual(EntropyConfig.MAX_EXPLOSIONS_PER_SERVER_TICK.get(), 1, "Keep default global blast budget");
        h.assertValueEqual(EntropyConfig.MAX_CANDIDATE_CHECKS_PER_SERVER_TICK.get(), 64, "Keep default candidate budget");
        h.assertValueEqual(EntropyConfig.MAX_ENTITY_CHECKS_PER_SERVER_TICK.get(), 128, "Keep default entity budget");
        h.assertValueEqual(EntropyConfig.MAX_PLANT_CHECKS_PER_SERVER_TICK.get(), 256, "Keep default plant budget");
        // Isolate only candidate/ledger fixtures, using the shipped backend class
        // against real levels and events. Never install a second authoritative backend.
        EntropySavedData data = new EntropySavedData(); Object backend;
        try {
            var constructor = Class.forName("dev.skycore.entropy.ServerEntropyBackend")
                .getDeclaredConstructor(MinecraftServer.class, EntropySavedData.class);
            constructor.setAccessible(true); backend = constructor.newInstance(server, data);
        } catch (ReflectiveOperationException failure) { throw new IllegalStateException(failure); }
        for (var level : List.of(overworld, nether)) call(backend, "loaded", new Class<?>[]{ServerLevel.class, int.class, int.class}, level, center.getX() >> 4, center.getZ() >> 4);
        var emitter = EntropyIntegrationTests.place(h, first, center.below(2), EntropyContent.ENTROPY_FIELD.get());
        first.setShiftKeyDown(true); EntropyIntegrationTests.use(h, first, emitter.getBlockPos()); first.setShiftKeyDown(false);
        @SuppressWarnings("unchecked") var ledger = (Map<UUID, EntropySavedData.Machine>)read(data, "machines");
        ledger.put(emitter.machineId(), new EntropySavedData.Machine(emitter.machineId(), TeamAccess.team(first).orElseThrow(),
            overworld.dimension().location().toString(), emitter.getBlockPos(), false, true, 0));
        call(backend, "rebuild", new Class<?>[]{});
        cleanup(h, () -> overworld.setBlock(emitter.getBlockPos(), Blocks.AIR.defaultBlockState(), 2 | 16));
        // Queue pressure observes the real 128-check cap, including removed entities.
        for (var level : List.of(overworld, nether)) for (int n = 0; n < 80; n++) {
            var mob = EntityType.COW.create(level); mob.setNoAi(true); mob.setNoGravity(true);
            mob.setPos(center.getCenter()); level.addFreshEntity(mob);
            call(backend, "joined", new Class<?>[]{net.minecraft.world.entity.Entity.class}, mob);
            cleanup(h, mob::discard);
        }
        int[] maxima = new int[4];
        h.onEachTick(() -> {
            long ticks = ((Number)read(backend, "ticks")).longValue(); if (ticks >= 4800) return;
            for (var level : List.of(overworld, nether)) {
                var chunk = new ChunkPos(center);
                for (int x : new int[]{0, 15}) for (int z : new int[]{0, 15})
                    h.assertTrue(area(backend, level, new BlockPos(chunk.getMinBlockX() + x, 80, chunk.getMinBlockZ() + z)), "Every sampled candidate retains a full blast halo");
            }
            call(backend, "tick", new Class<?>[]{}); ticks++;
            int candidates = ((Number)read(backend, "lastCandidates")).intValue();
            int entities = ((Number)read(backend, "lastEntities")).intValue();
            int plants = ((Number)read(backend, "lastPlants")).intValue();
            int explosions = ((Number)read(backend, "lastExplosions")).intValue();
            maxima[0] = Math.max(maxima[0], candidates); maxima[1] = Math.max(maxima[1], entities);
            maxima[2] = Math.max(maxima[2], plants); maxima[3] = Math.max(maxima[3], explosions);
            h.assertTrue(candidates <= 64 && entities <= 128 && plants <= 256 && explosions <= 1, "Global default budgets hold every real test tick");
            h.assertValueEqual(explosions, ticks % 1200 == 0 ? 1 : 0, "Only one blast per synchronous expiry, no catch-up on intervening ticks");
        });
        final int count = dimensionCount;
        h.startSequence().thenWaitUntil(() -> h.assertValueEqual(((Number)read(backend, "ticks")).longValue(), 4800L, "Four default periods in real test ticks"))
            .thenExecute(() -> {
                @SuppressWarnings("unchecked") var totals = (Map<String, Integer>)read(backend, "explosionTotals");
                int a = totals.getOrDefault(overworld.dimension().location().toString(), 0), b = totals.getOrDefault(nether.dimension().location().toString(), 0);
                h.assertTrue(a == 2 && b == 2, "Both active dimensions receive two opportunities, despite full-pack dimension ordering: " + a + "/" + b);
                h.assertValueEqual(maxima[1], 128, "Entity queue pressure actually reaches default cap");
                h.assertValueEqual(maxima[2], 256, "Plant work actually reaches default cap");
                var far = new BlockPos(28_000_000, 80, 28_000_000);
                h.assertFalse(area(backend, overworld, far), "Unloaded blast rejected"); blast(backend, overworld, far);
                h.assertTrue(overworld.getChunkSource().getChunkNow(far.getX() >> 4, far.getZ() >> 4) == null, "Rejection does not force chunk loading");
                System.out.println("SKYPACK_ENTROPY_BUDGET_PASS dimensions=" + count + " ticks=4800 distribution=" + a + "/" + b + " maxima=" + Arrays.toString(maxima));
            }).thenSucceed();
    }
}
