package com.shimae.hollowmarchfix;

import com.mojang.logging.LogUtils;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.fml.common.Mod;

@Mod(value = "hollowmarch_obelisk_fix", dist = Dist.DEDICATED_SERVER)
public final class HollowmarchObeliskFixMod {
    public HollowmarchObeliskFixMod() {
        LogUtils.getLogger().info(
            "Hollowmarch obelisk sync chunk load fix active (Sea/Traveler scan interval: {} ticks) and "
                + "Level#updateNeighbourForOutputSignal unloaded-chunk guard active",
            ObeliskScanHelper.SCAN_INTERVAL);
    }
}
