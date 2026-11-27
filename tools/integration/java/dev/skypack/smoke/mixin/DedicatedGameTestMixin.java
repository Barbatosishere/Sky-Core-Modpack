package dev.skypack.smoke.mixin;

import com.mojang.authlib.GameProfile;
import com.mojang.authlib.GameProfileRepository;
import com.mojang.authlib.yggdrasil.ServicesKeySet;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestServer;
import net.minecraft.server.Services;
import net.minecraft.server.WorldLoader;
import net.minecraft.server.players.GameProfileCache;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.dimension.LevelStem;
import net.minecraft.world.level.levelgen.WorldDimensions;
import org.objectweb.asm.Opcodes;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** QA only: exercise dedicated-server branches in a DEDICATED_SERVER JVM. */
@Mixin(GameTestServer.class)
public abstract class DedicatedGameTestMixin {
    @Inject(method = "isDedicatedServer", at = @At("HEAD"), cancellable = true)
    private void skypack$dedicatedServer(CallbackInfoReturnable<Boolean> result) {
        // Vanilla returns false here. FTB Backups then tries to inspect a client
        // IntegratedServer, which does not exist on this distribution.
        result.setReturnValue(true);
    }

    @Redirect(method = "lambda$create$1", at = @At(value = "INVOKE",
            target = "Lnet/minecraft/world/level/levelgen/WorldDimensions;bake(Lnet/minecraft/core/Registry;)Lnet/minecraft/world/level/levelgen/WorldDimensions$Complete;"))
    private static WorldDimensions.Complete skypack$datapackDimensions(WorldDimensions preset, Registry<LevelStem> empty,
            LevelSettings settings, WorldLoader.DataLoadContext context) {
        // Vanilla bakes against an empty stem registry, dropping datapack dimensions such
        // as Sky Core's team realms. A dedicated server bakes against the datapack's.
        return preset.bake(context.datapackDimensions().registryOrThrow(Registries.LEVEL_STEM));
    }

    @Redirect(method = "<init>", at = @At(value = "FIELD", opcode = Opcodes.GETSTATIC,
            target = "Lnet/minecraft/gametest/framework/GameTestServer;NO_SERVICES:Lnet/minecraft/server/Services;"))
    private static Services skypack$offlineProfileCache() {
        // Vanilla has no profile services in GameTest. Real login listeners such
        // as SkyblockBuilder enumerate this cache even for offline fake players.
        GameProfileRepository repository = (names, callback) -> {
            for (String name : names) {
                var id = UUID.nameUUIDFromBytes(("OfflinePlayer:" + name).getBytes(StandardCharsets.UTF_8));
                callback.onProfileLookupSucceeded(new GameProfile(id, name));
            }
        };
        return new Services(null, ServicesKeySet.EMPTY, repository, new GameProfileCache(repository, new File("usercache.json")));
    }
}
