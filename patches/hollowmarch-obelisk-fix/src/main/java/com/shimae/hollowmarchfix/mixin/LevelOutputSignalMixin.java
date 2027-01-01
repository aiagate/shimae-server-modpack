package com.shimae.hollowmarchfix.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.shimae.hollowmarchfix.LevelOutputSignalHelper;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(value = Level.class, remap = false)
abstract class LevelOutputSignalMixin {
    @WrapOperation(
        method = "updateNeighbourForOutputSignal(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/Block;)V",
        at = @At(value = "INVOKE",
            target = "Lnet/minecraft/world/level/Level;getBlockState"
                + "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;"),
        remap = false,
        require = 2
    )
    private BlockState shimae$guardOutputSignalBlockState(Level level, BlockPos pos, Operation<BlockState> original) {
        return LevelOutputSignalHelper.getLoadedBlockStateOrAir(level, pos, original);
    }
}
