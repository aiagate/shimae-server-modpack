package com.shimae.hollowmarchfix;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

public final class LevelOutputSignalHelper {
    private LevelOutputSignalHelper() {
    }

    public static BlockState getLoadedBlockStateOrAir(Level level, BlockPos pos, Operation<BlockState> original) {
        if (level instanceof ServerLevel serverLevel
            && serverLevel.getChunkSource().getChunkNow(pos.getX() >> 4, pos.getZ() >> 4) == null) {
            return Blocks.AIR.defaultBlockState();
        }
        return original.call(level, pos);
    }
}
