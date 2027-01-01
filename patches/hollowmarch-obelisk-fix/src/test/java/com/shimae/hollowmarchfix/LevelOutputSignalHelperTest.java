package com.shimae.hollowmarchfix;

import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.fail;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.verifyNoMoreInteractions;
import static org.mockito.Mockito.when;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import java.util.List;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.neoforged.fml.loading.LoadingModList;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

class LevelOutputSignalHelperTest {
    private static final BlockPos POS = new BlockPos(-1, 64, 32);

    @BeforeAll
    static void bootstrapMinecraft() {
        SharedConstants.tryDetectVersion();
        LoadingModList.of(List.of(), List.of(), List.of(), List.of(), Map.of());
        Bootstrap.bootStrap();
    }

    @Test
    void unloadedServerChunkReturnsAirWithoutCallingOriginal() {
        ServerLevel level = mock(ServerLevel.class);
        ServerChunkCache chunks = mock(ServerChunkCache.class);
        when(level.getChunkSource()).thenReturn(chunks);

        assertSame(Blocks.AIR.defaultBlockState(), LevelOutputSignalHelper.getLoadedBlockStateOrAir(level, POS,
            args -> fail("The original operation would read an unloaded chunk")));

        verify(chunks).getChunkNow(-1, 2);
        verifyNoMoreInteractions(chunks);
    }

    @Test
    void loadedServerChunkReturnsOriginalResult() {
        ServerLevel level = mock(ServerLevel.class);
        ServerChunkCache chunks = mock(ServerChunkCache.class);
        when(level.getChunkSource()).thenReturn(chunks);
        when(chunks.getChunkNow(-1, 2)).thenReturn(mock(LevelChunk.class));

        assertSame(Blocks.STONE.defaultBlockState(),
            LevelOutputSignalHelper.getLoadedBlockStateOrAir(level, POS, originalReturningStone(level)));

        verify(chunks).getChunkNow(-1, 2);
        verifyNoMoreInteractions(chunks);
    }

    @Test
    void otherLevelsReturnOriginalResultWithoutCheckingChunks() {
        Level level = mock(Level.class);

        assertSame(Blocks.STONE.defaultBlockState(),
            LevelOutputSignalHelper.getLoadedBlockStateOrAir(level, POS, originalReturningStone(level)));

        verifyNoInteractions(level);
    }

    private static Operation<BlockState> originalReturningStone(Level level) {
        return args -> {
            assertSame(level, args[0]);
            assertSame(POS, args[1]);
            return Blocks.STONE.defaultBlockState();
        };
    }
}
