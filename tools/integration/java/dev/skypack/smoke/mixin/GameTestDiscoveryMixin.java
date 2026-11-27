package dev.skypack.smoke.mixin;

import dev.skypack.smoke.PackIntegrationTests;
import net.minecraft.gametest.framework.GameTestRegistry;
import net.neoforged.neoforge.gametest.GameTestHooks;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Scope QA discovery only; unrelated shipped mod tests can reference absent optional mods. */
@Mixin(value = GameTestHooks.class, remap = false)
public abstract class GameTestDiscoveryMixin {
    @Inject(method = "registerGametests", at = @At("HEAD"), cancellable = true, remap = false)
    private static void skypack$onlyThisSuite(CallbackInfo callback) {
        boolean hazardsOnly = Boolean.getBoolean("skypack.hazardsOnly");
        if (!hazardsOnly) GameTestRegistry.register(PackIntegrationTests.class);
        if (!Boolean.getBoolean("skypack.legacyCore")) {
            try {
                if (!hazardsOnly) GameTestRegistry.register(Class.forName("dev.skypack.smoke.EntropyIntegrationTests"));
                GameTestRegistry.register(Class.forName("dev.skypack.smoke.EntropyHazardTests"));
            }
            catch (ClassNotFoundException failure) { throw new IllegalStateException(failure); }
        }
        callback.cancel();
    }
}
