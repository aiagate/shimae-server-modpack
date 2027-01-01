package com.shimae.hollowmarchfix.mixin;

import com.overyourhead.hollowmarch.common.block.obelisk.LevitationObeliskBlock;
import com.shimae.hollowmarchfix.ObeliskScanHelper;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(value = LevitationObeliskBlock.LevitationLogic.class, remap = false)
public abstract class LevitationLogicMixin {
    @Inject(method = "isPlayerInRadius(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;I)Z",
        at = @At("HEAD"), cancellable = true, remap = false)
    private static void shimae$scanLoadedChunks(Level level, Player player, int radius, CallbackInfoReturnable<Boolean> cir) {
        cir.setReturnValue(ObeliskScanHelper.isBlockInLoadedRadius(level, player, radius, LevitationObeliskBlock.class));
    }
}
