package com.shimae.hollowmarchfix.mixin;

import com.overyourhead.hollowmarch.common.block.obelisk.TravelerObeliskBlock;
import com.shimae.hollowmarchfix.ObeliskScanHelper;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(value = TravelerObeliskBlock.TravelerObeliskLogic.class, remap = false)
public abstract class TravelerObeliskLogicMixin {
    @Inject(method = "onPlayerTick(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V",
        at = @At("HEAD"), cancellable = true, remap = false)
    private static void shimae$skipUnscheduledTick(PlayerTickEvent.Post event, CallbackInfo ci) {
        Player player = event.getEntity();
        if (ObeliskScanHelper.shouldSkipTick(player.level(), player, ObeliskScanHelper.SCAN_INTERVAL)) {
            ci.cancel();
        }
    }

    @Inject(method = "isPlayerInRadius(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;I)Z",
        at = @At("HEAD"), cancellable = true, remap = false)
    private static void shimae$scanLoadedChunks(Level level, Player player, int radius, CallbackInfoReturnable<Boolean> cir) {
        cir.setReturnValue(ObeliskScanHelper.isBlockInLoadedRadius(level, player, radius, TravelerObeliskBlock.class));
    }
}
