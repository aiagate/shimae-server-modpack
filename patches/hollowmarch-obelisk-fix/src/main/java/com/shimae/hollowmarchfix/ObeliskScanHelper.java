package com.shimae.hollowmarchfix;

import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.chunk.LevelChunk;

public final class ObeliskScanHelper {
    public static final int SCAN_INTERVAL = Integer.getInteger("shimae.hollowmarchfix.interval", 10);

    private ObeliskScanHelper() {
    }

    public static boolean shouldSkipTick(Level level, Player player, int interval) {
        return !level.isClientSide() && interval > 1
            && Math.floorMod(level.getGameTime() + (long) player.getId(), interval) != 0L;
    }

    public static boolean isBlockInLoadedRadius(Level level, Player player, int radius,
                                                Class<? extends Block> targetBlockClass) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return false;
        }

        BlockPos center = player.blockPosition();
        int minY = Math.max(center.getY() - radius, level.getMinBuildHeight());
        int maxY = Math.min(center.getY() + radius, level.getMaxBuildHeight() - 1);
        if (minY > maxY) {
            return false;
        }

        int minX = center.getX() - radius;
        int maxX = center.getX() + radius;
        int minZ = center.getZ() - radius;
        int maxZ = center.getZ() + radius;
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        ServerChunkCache chunks = serverLevel.getChunkSource();

        // Visit the intersection of each chunk column and the scan cube with one lookup per chunk.
        for (int chunkX = minX >> 4; chunkX <= (maxX >> 4); chunkX++) {
            int startX = Math.max(minX, chunkX << 4);
            int endX = Math.min(maxX, (chunkX << 4) + 15);
            for (int chunkZ = minZ >> 4; chunkZ <= (maxZ >> 4); chunkZ++) {
                LevelChunk chunk = chunks.getChunkNow(chunkX, chunkZ);
                if (chunk == null) {
                    continue;
                }

                int startZ = Math.max(minZ, chunkZ << 4);
                int endZ = Math.min(maxZ, (chunkZ << 4) + 15);
                for (int x = startX; x <= endX; x++) {
                    for (int z = startZ; z <= endZ; z++) {
                        for (int y = minY; y <= maxY; y++) {
                            if (targetBlockClass.isInstance(chunk.getBlockState(pos.set(x, y, z)).getBlock())) {
                                return true;
                            }
                        }
                    }
                }
            }
        }
        return false;
    }
}
