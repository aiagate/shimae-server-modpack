package com.shimae.hollowmarchfix;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.verifyNoMoreInteractions;
import static org.mockito.Mockito.when;

import com.overyourhead.hollowmarch.common.block.obelisk.SeaObeliskBlock;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.neoforged.fml.loading.LoadingModList;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class ObeliskScanHelperTest {
    @BeforeAll
    static void bootstrapMinecraft() {
        SharedConstants.tryDetectVersion();
        LoadingModList.of(List.of(), List.of(), List.of(), List.of(), Map.of());
        Bootstrap.bootStrap();
    }

    @Test
    void distributesPlayersAcrossAllTenTicks() {
        Level level = mock(Level.class);
        Player player = mock(Player.class);
        for (long tick = 0; tick < 10; tick++) {
            when(level.getGameTime()).thenReturn(tick);
            int scheduledPlayers = 0;
            for (int id = 0; id < 10; id++) {
                when(player.getId()).thenReturn(id);
                if (!ObeliskScanHelper.shouldSkipTick(level, player, 10)) {
                    assertEquals(0, (tick + id) % 10);
                    scheduledPlayers++;
                }
            }
            assertEquals(1, scheduledPlayers);
        }
    }

    @ParameterizedTest
    @CsvSource({
        "0, -1, 10, true",
        "0, -10, 10, false",
        "-11, 1, 10, false",
        "3000000000, 2147483647, 10, true",
        "3000000000, 2147483640, 10, false",
        "9223372036854775807, -7, 10, false",
        "42, 17, 1, false",
        "42, 17, 0, false",
        "42, 17, -2, false"
    })
    void handlesSignedValuesAndDisabledIntervals(long tick, int id, int interval, boolean skipped) {
        Level level = mock(Level.class);
        Player player = mock(Player.class);
        when(level.getGameTime()).thenReturn(tick);
        when(player.getId()).thenReturn(id);
        assertEquals(skipped, ObeliskScanHelper.shouldSkipTick(level, player, interval));
    }

    @Test
    void neverThrottlesOrScansClientLevels() {
        Level client = mock(Level.class);
        Player player = mock(Player.class);
        when(client.isClientSide()).thenReturn(true);

        assertFalse(ObeliskScanHelper.shouldSkipTick(client, player, 10));
        assertFalse(ObeliskScanHelper.isBlockInLoadedRadius(client, player, 5, SeaObeliskBlock.class));

        verify(client).isClientSide();
        verifyNoMoreInteractions(client);
        verifyNoInteractions(player);
    }

    @Test
    void unloadedChunksAreSkippedWithoutAnyOtherAccess() {
        Scan scan = new Scan(new BlockPos(16, 0, 16));

        assertFalse(scan.findObelisk());
        scan.verifyLookups(0, 0, 1, 1);
        verify(scan.level).getMinBuildHeight();
        verify(scan.level).getMaxBuildHeight();
        verify(scan.level).getChunkSource();
        verifyNoMoreInteractions(scan.level);
    }

    @ParameterizedTest
    @CsvSource({"8,8,0,0", "-16,-16,-2,-1"})
    void readsEveryBlockInCubeWithOneLookupPerChunk(int x, int z, int minChunk, int maxChunk) {
        Scan scan = new Scan(new BlockPos(x, 0, z));
        Set<BlockPos> visited = new HashSet<>();
        BlockPos[] mutablePosition = {null};

        for (int chunkX = minChunk; chunkX <= maxChunk; chunkX++) {
            for (int chunkZ = minChunk; chunkZ <= maxChunk; chunkZ++) {
                LevelChunk chunk = mock(LevelChunk.class);
                when(scan.chunks.getChunkNow(chunkX, chunkZ)).thenReturn(chunk);
                int expectedChunkX = chunkX;
                int expectedChunkZ = chunkZ;
                when(chunk.getBlockState(any(BlockPos.class))).thenAnswer(call -> {
                    BlockPos pos = call.getArgument(0);
                    assertEquals(expectedChunkX, pos.getX() >> 4);
                    assertEquals(expectedChunkZ, pos.getZ() >> 4);
                    assertTrue(Math.abs(pos.getX() - x) <= 5);
                    assertTrue(Math.abs(pos.getY()) <= 5);
                    assertTrue(Math.abs(pos.getZ() - z) <= 5);
                    if (mutablePosition[0] == null) {
                        mutablePosition[0] = pos;
                    }
                    assertSame(mutablePosition[0], pos);
                    assertTrue(visited.add(pos.immutable()));
                    return Blocks.AIR.defaultBlockState();
                });
            }
        }

        assertFalse(scan.findObelisk());
        assertEquals(1_331, visited.size());
        scan.verifyLookups(minChunk, minChunk, maxChunk, maxChunk);
    }

    @ParameterizedTest
    @CsvSource({"16,0,16", "21,5,21"})
    void findsBlockAtCenterAndInclusiveEdgeBesideUnloadedChunks(int x, int y, int z) {
        Scan scan = new Scan(new BlockPos(16, 0, 16));
        LevelChunk chunk = mock(LevelChunk.class);
        BlockPos obelisk = new BlockPos(x, y, z);
        SeaObeliskBlock block = mock(SeaObeliskBlock.class);
        BlockState obeliskState = mock(BlockState.class);
        when(obeliskState.getBlock()).thenReturn(block);
        when(scan.chunks.getChunkNow(1, 1)).thenReturn(chunk);
        when(chunk.getBlockState(any(BlockPos.class))).thenAnswer(call ->
            obelisk.equals(call.getArgument(0)) ? obeliskState : Blocks.AIR.defaultBlockState());

        assertTrue(scan.findObelisk());
        scan.verifyLookups(0, 0, 1, 1);
    }

    @ParameterizedTest
    @CsvSource({"-64, -64, -59", "319, 314, 319"})
    void clampsBothBuildHeightBoundaries(int centerY, int minY, int maxY) {
        Scan scan = new Scan(new BlockPos(8, centerY, 8));
        LevelChunk chunk = mock(LevelChunk.class);
        when(scan.chunks.getChunkNow(0, 0)).thenReturn(chunk);
        when(chunk.getBlockState(any(BlockPos.class))).thenAnswer(call -> {
            BlockPos pos = call.getArgument(0);
            assertTrue(pos.getY() >= minY && pos.getY() <= maxY);
            return Blocks.AIR.defaultBlockState();
        });

        assertFalse(scan.findObelisk());
        verify(chunk, times(11 * 11 * (maxY - minY + 1))).getBlockState(any(BlockPos.class));
        scan.verifyLookups(0, 0, 0, 0);
    }

    @Test
    void scanEntirelyOutsideBuildHeightDoesNotLookUpChunks() {
        Scan scan = new Scan(new BlockPos(8, 400, 8));
        assertFalse(scan.findObelisk());
        verifyNoInteractions(scan.chunks);
    }

    private static final class Scan {
        private final ServerLevel level = mock(ServerLevel.class);
        private final ServerChunkCache chunks = mock(ServerChunkCache.class);
        private final Player player = mock(Player.class);

        private Scan(BlockPos center) {
            when(level.getMinBuildHeight()).thenReturn(-64);
            when(level.getMaxBuildHeight()).thenReturn(320);
            when(level.getChunkSource()).thenReturn(chunks);
            when(player.blockPosition()).thenReturn(center);
        }

        private boolean findObelisk() {
            return ObeliskScanHelper.isBlockInLoadedRadius(level, player, 5, SeaObeliskBlock.class);
        }

        private void verifyLookups(int minX, int minZ, int maxX, int maxZ) {
            for (int chunkX = minX; chunkX <= maxX; chunkX++) {
                for (int chunkZ = minZ; chunkZ <= maxZ; chunkZ++) {
                    verify(chunks).getChunkNow(chunkX, chunkZ);
                }
            }
            verifyNoMoreInteractions(chunks);
        }
    }
}
