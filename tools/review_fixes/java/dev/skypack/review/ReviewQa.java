package dev.skypack.review;

import com.google.gson.*;
import com.mojang.authlib.GameProfile;
import dev.skycore.journey.JourneyWorldData;
import dev.skycore.journey.JourneyWorlds;
import dev.skycore.progress.*;
import io.netty.channel.embedded.EmbeddedChannel;
import java.nio.file.*;
import java.util.*;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.Connection;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.PacketFlow;
import net.minecraft.network.protocol.common.*;
import net.minecraft.network.protocol.game.*;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.level.ClientInformation;
import net.minecraft.server.network.CommonListenerCookie;
import net.minecraft.world.level.*;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;
import net.neoforged.neoforge.network.connection.ConnectionType;
import net.neoforged.neoforge.network.registration.NetworkRegistry;

/** External QA fixture only. This mod is never copied to the player's instance. */
@Mod("skypack_review_qa")
public final class ReviewQa {
    static final Gson JSON = new GsonBuilder().setPrettyPrinting().create();
    static Case current;
    static JsonObject last = new JsonObject();
    public ReviewQa() {
        if (!Boolean.getBoolean("skypack.reviewQA")) throw new IllegalStateException("QA mod requires explicit external launch property");
        NeoForge.EVENT_BUS.addListener(ReviewQa::commands);
        NeoForge.EVENT_BUS.addListener(ReviewQa::tick);
        RefinementCase.registerObservers();
    }
    private static void commands(RegisterCommandsEvent event) {
        var root = Commands.literal("reviewqa").requires(source -> source.hasPermission(4));
        root.then(Commands.literal("status").executes(context -> {
            var state = current == null ? last : current.snapshot();
            context.getSource().sendSystemMessage(Component.literal(JSON.toJson(state))); return 1;
        }));
        root.then(Commands.literal("abort").executes(context -> {
            if (current != null) current.finish(false, "Stopped by external QA controller; no acceptance claimed");
            return 1;
        }));
        for (String name : List.of("portals_nether", "portals_end", "refinement", "ledger_probe")) {
            root.then(Commands.literal(name).executes(context -> {
                if (current != null) throw new IllegalStateException("An external QA case is already running");
                MinecraftServer server = context.getSource().getServer();
                current = name.equals("refinement") ? new RefinementCase(server)
                        : name.equals("ledger_probe") ? new LedgerCase(server) : new PortalCase(server, name.endsWith("end"));
                try { current.start(); }
                catch (Throwable failure) { current.finish(false, "Fixture start failed: " + failure); throw new IllegalStateException(failure); }
                context.getSource().sendSystemMessage(Component.literal("reviewqa_started=" + name)); return 1;
            }));
        }
        event.getDispatcher().register(root);
    }
    private static void tick(ServerTickEvent.Post event) {
        Case run = current;
        if (run == null) return;
        try {
            run.age++;
            for (Actor actor : run.actors) actor.tick();
            run.tick();
        } catch (Throwable failure) { run.finish(false, failure.toString()); }
    }
    static void require(boolean value, String message) {
        if (!value) throw new IllegalStateException(message);
    }
    static UUID team(ServerPlayer player) { return TeamAccess.team(player).orElseThrow(); }
    static void seed(ServerPlayer player, JourneyMilestone target) {
        var data = TeamProgressData.get(player.server);
        for (Milestone m : Milestone.values()) data.grant(team(player), m);
        for (JourneyMilestone m : JourneyMilestone.values()) {
            data.grantJourney(team(player), m);
            if (m == target) break;
        }
        require(data.has(team(player), target.id()), "Fixture failed to set prerequisite " + target.id());
    }
    static final class Actor implements AutoCloseable {
        final ServerPlayer player;
        final Connection connection;
        final EmbeddedChannel channel;
        Actor(MinecraftServer server) {
            UUID id = UUID.randomUUID();
            var profile = new GameProfile(id, "rqa_" + id.toString().substring(0, 8));
            var cookie = new CommonListenerCookie(profile, 0, ClientInformation.createDefault(), false, ConnectionType.NEOFORGE);
            player = new ServerPlayer(server, server.overworld(), profile, cookie.clientInformation());
            connection = new Connection(PacketFlow.SERVERBOUND);
            channel = new EmbeddedChannel(connection);
            NetworkRegistry.configureMockConnection(connection);
            server.getPlayerList().placeNewPlayer(connection, player, cookie);
            server.getConnection().getConnections().add(connection);
            player.setGameMode(GameType.SURVIVAL);
            player.setNoGravity(true);
            player.getFoodData().setFoodLevel(20);
            player.getInventory().clearContent();
            require(TeamAccess.team(player).isPresent(), "Actual FTB team was not created");
        }
        void tick() {
            if (!player.server.getPlayerList().getPlayers().contains(player)) throw new IllegalStateException("QA player disconnected");
            player.serverLevel().getChunkSource().move(player);
            Object packet;
            while ((packet = channel.readOutbound()) != null) {
                if (packet instanceof ClientboundKeepAlivePacket keepAlive)
                    player.connection.handleKeepAlive(new ServerboundKeepAlivePacket(keepAlive.getId()));
                if (packet instanceof ClientboundPlayerPositionPacket position)
                    player.connection.handleAcceptTeleportPacket(new ServerboundAcceptTeleportationPacket(position.getId()));
            }
        }
        @Override public void close() {
            player.server.getPlayerList().remove(player);
            player.server.getConnection().getConnections().remove(connection);
            connection.disconnect(Component.literal("External QA complete"));
            channel.finishAndReleaseAll();
        }
    }
    abstract static class Case {
        final MinecraftServer server;
        final String name;
        final List<Actor> actors = new ArrayList<>();
        final JsonArray observations = new JsonArray();
        long age, stageStart;
        int stage;
        boolean finished;
        Case(MinecraftServer server, String name) { this.server = server; this.name = name; }
        Actor actor() { Actor value = new Actor(server); actors.add(value); return value; }
        abstract void start();
        abstract void tick();
        void next(int value) { stage = value; stageStart = age; observe("stage_" + value); }
        JsonObject snapshot() {
            var result = new JsonObject(); result.addProperty("case", name); result.addProperty("status", "running");
            result.addProperty("age_ticks", age); result.addProperty("stage", stage);
            var players = new JsonArray();
            for (Actor actor : actors) {
                var p = new JsonObject(); p.addProperty("player", actor.player.getGameProfile().getName());
                p.addProperty("team", team(actor.player).toString());
                p.addProperty("dimension", actor.player.level().dimension().location().toString()); players.add(p);
                p.addProperty("native_player_ticks", actor.player.tickCount); p.addProperty("portal_cooldown", actor.player.getPortalCooldown());
                var progress = TeamProgressData.get(server);
                p.addProperty("storm_unlocked", progress.has(team(actor.player), JourneyMilestone.STORM.id()));
                p.addProperty("cognition_unlocked", progress.has(team(actor.player), JourneyMilestone.COGNITION.id()));
            }
            result.add("actors", players); return result;
        }
        void observe(String label) {
            var result = snapshot(); result.addProperty("label", label); observations.add(result);
        }
        void finish(boolean passed, String detail) {
            if (finished) return;
            finished = true;
            var result = snapshot(); result.addProperty("status", passed ? "passed" : "failed"); result.addProperty("detail", detail);
            result.add("observations", observations); last = result; current = null;
            try {
                var directory = Path.of("review-qa-results"); Files.createDirectories(directory);
                Files.writeString(directory.resolve(name + ".json"), JSON.toJson(result) + "\n");
                System.out.println("REVIEW_QA_" + (passed ? "PASS " : "FAIL ") + name + " " + detail);
            } catch (Exception failure) { throw new RuntimeException(failure); }
            finally { for (Actor actor : actors) actor.close(); }
        }
    }
    static final class PortalCase extends Case {
        final boolean end;
        final String realm;
        ServerPlayer first, second;
        ServerLevel firstDestination, secondDestination;
        final Map<UUID, BlockPos> portals = new HashMap<>();
        final Map<UUID, ServerLevel> sources = new HashMap<>();
        int touches;
        PortalCase(MinecraftServer server, boolean end) { super(server, end ? "portals_end" : "portals_nether"); this.end = end; realm = end ? "end" : "nether"; }
        @Override void start() {
            first = actor().player; second = actor().player;
            var data = TeamProgressData.get(server);
            require(!data.has(team(first), (end ? JourneyMilestone.COGNITION : JourneyMilestone.STORM).id())
                    && !data.has(team(second), (end ? JourneyMilestone.COGNITION : JourneyMilestone.STORM).id()), "Locked portal fixture inherited a milestone");
            prepare(first, server.overworld(), 1024); prepare(second, server.overworld(), 1040); observe("locked_legacy_world");
        }
        void prepare(ServerPlayer player, ServerLevel level, int x) {
            BlockPos center = new BlockPos(x, 100, 1024);
            for (BlockPos p : BlockPos.betweenClosed(center.offset(-2, -1, -1), center.offset(2, 4, 1))) level.setBlock(p, Blocks.AIR.defaultBlockState(), 3);
            for (BlockPos p : BlockPos.betweenClosed(center.offset(-2, -1, -1), center.offset(2, -1, 1))) level.setBlock(p, Blocks.OBSIDIAN.defaultBlockState(), 3);
            if (end) level.setBlock(center, Blocks.END_PORTAL.defaultBlockState(), 3);
            else {
                for (int y = -1; y <= 3; y++) for (int dx = -1; dx <= 2; dx++) {
                    boolean frame = y == -1 || y == 3 || dx == -1 || dx == 2;
                    if (frame) level.setBlock(center.offset(dx, y, 0), Blocks.OBSIDIAN.defaultBlockState(), 3);
                }
                // Vanilla PortalShape.createPortalBlocks uses UPDATE_CLIENTS | UPDATE_KNOWN_SHAPE.
                // Build the complete frame before placing its interior, so neighbor validation cannot destroy it mid-build.
                for (int y = 0; y < 3; y++) for (int dx = 0; dx < 2; dx++)
                    level.setBlock(center.offset(dx, y, 0), Blocks.NETHER_PORTAL.defaultBlockState().setValue(NetherPortalBlock.AXIS, Direction.Axis.X), 18);
            }
            require(level.getBlockState(center).is(end ? Blocks.END_PORTAL : Blocks.NETHER_PORTAL), "Native portal fixture did not remain present");
            player.teleportTo(level, x + 0.5, end ? 100.1 : 100, 1024.5, Set.of(), 0, 0);
            require(player.serverLevel() == level, "QA source positioning was denied");
            player.setPortalCooldown(0); player.setDeltaMovement(Vec3.ZERO);
            portals.put(player.getUUID(), center); sources.put(player.getUUID(), level);
        }
        void touch(ServerPlayer player) {
            var source = sources.get(player.getUUID());
            if (source != null && player.serverLevel() == source) {
                var pos = portals.get(player.getUUID());
                require(source.getBlockState(pos).is(end ? Blocks.END_PORTAL : Blocks.NETHER_PORTAL), "Native portal fixture disappeared");
                source.getBlockState(pos).entityInside(source, pos, player); touches++;
            }
        }
        void owned(ServerPlayer player, String suffix) {
            require(JourneyWorlds.owned(player, player.serverLevel()) && player.level().dimension().location().getPath().endsWith("/" + suffix),
                    "Expected own " + suffix + ", got " + player.level().dimension().location());
            require(!player.level().dimension().equals(Level.NETHER) && !player.level().dimension().equals(Level.END), "Entered shared vanilla dimension");
        }
        @Override void tick() {
            require(age < 1300, "Portal fixture timed out");
            touch(first); touch(second);
            if (age - stageStart < 160) return; // Retain the vanilla 80-tick survival Nether residence delay.
            if (stage == 0) {
                require(first.level().dimension().equals(Level.OVERWORLD) && second.level().dimension().equals(Level.OVERWORLD), "Locked legacy portal bypassed milestone gate");
                seed(first, end ? JourneyMilestone.COGNITION : JourneyMilestone.STORM);
                prepare(first, server.overworld(), 1024); sources.remove(second.getUUID()); next(1);
            } else if (stage == 1) {
                owned(first, realm); firstDestination = first.serverLevel();
                prepare(first, firstDestination, 1056);
                seed(second, end ? JourneyMilestone.COGNITION : JourneyMilestone.STORM);
                prepare(second, server.overworld(), 1040); next(2);
            } else if (stage == 2) {
                owned(first, "sky"); owned(second, realm); secondDestination = second.serverLevel();
                require(firstDestination != secondDestination, "Two teams share a realm destination");
                prepare(first, first.serverLevel(), 1072); sources.remove(second.getUUID()); next(3);
            } else if (stage == 3) {
                owned(first, realm); require(first.serverLevel() == firstDestination, "Own-sky portal changed world slot");
                prepare(first, first.serverLevel(), 1056); next(4);
            } else {
                owned(first, "sky"); owned(second, realm);
                observe("return_to_own_sky"); last.addProperty("native_portal_touches", touches);
                finish(true, "Locked legacy gates, unlocked two-team routing, own-sky entry and native portal return verified; touches=" + touches);
            }
        }
    }
    static final class LedgerCase extends Case {
        ServerPlayer player;
        int commandResult;
        String rejected = "";
        LedgerCase(MinecraftServer server) { super(server, "ledger_probe"); }
        @Override void start() {
            player = actor().player;
            try { commandResult = server.getCommands().getDispatcher().execute("skycore world enter", player.createCommandSourceStack()); }
            catch (Exception failure) { rejected = failure.toString(); }
            observe("entry_attempt");
        }
        @Override void tick() {
            if (age < 10) return;
            require(player.level().dimension().equals(Level.OVERWORLD), "Invalid ledger allowed a new team to enter/reinitialize a prior slot");
            require(commandResult == 0 || !rejected.isEmpty(), "Invalid ledger accepted a world entry command");
            finish(true, "Invalid ledger denied entry; return=" + commandResult + " exception=" + rejected);
        }
    }
}
