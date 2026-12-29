"""Build a lightweight installer input from a verified client manifest.

The Compose example uses itzg AUTO_CURSEFORGE to install from CurseForge by slug.
"""
import hashlib
import json
import re
import zipfile

import pack_io
import pack_validation


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


EXCLUDED_CONFIGS = frozenset(('MouseTweaks.cfg', 'aeronautics_windsound-client.toml',
    'appleskin-client.toml', 'atmosfera.json', 'entityculling.json', 'gpushift-client.toml', 'iris-excluded.json', 'iris.properties',
    'skinlayers.json', 'sodium-mixins.properties', 'sodium-options.json',
    'xaerohud.txt', 'xaeropatreon.txt', 'yungsmenutweaks-neoforge-1_21.toml'))
EXCLUDED_CONFIG_DIRS = frozenset(('sound_physics_remastered', 'xaero'))


def blobs(client, policy, refs, version, server_overrides=None):
    pack_validation.need(isinstance(version,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',version),
                 'unsafe release version')
    server_overrides = server_overrides or {}
    expected_hashes = policy['override_sha256'].get('server', {})
    pack_validation.need({n: hashlib.sha256(b).hexdigest() for n, b in server_overrides.items()} == expected_hashes,
                         'server overrides differ from the reviewed policy')
    with zipfile.ZipFile(client) as archive:
        client_names = archive.namelist()
        pack_io.check_server_override_overlap(client_names, server_overrides)
        for name, blob in server_overrides.items():
            pack_io.check_server_override_path(name)
            pack_validation.checked_override(blob, name)
        manifest = archive.read('manifest.json')
        pack_validation.need(pack_validation.parse_json(manifest)['version'] == version, 'client manifest version mismatch')
        # Use the reviewed server refs/settings.
        paths = {n:h for n,h in policy['override_sha256']['client'].items()
                 if n.startswith('overrides/config/') and
                 n.removeprefix('overrides/config/') not in EXCLUDED_CONFIGS and
                 n.split('/')[2] not in EXCLUDED_CONFIG_DIRS and
                 not n.endswith(('-client.toml', '-client.snbt', '-client.yaml'))}
        notices = {n:h for n,h in policy['override_sha256']['client'].items()
                   if n in ('overrides/LICENSE-Shimae.txt','overrides/THIRD-PARTY-NOTICES.txt')}
        pack_validation.need(paths and all(n.startswith('overrides/config/') for n in paths),
                     'server settings must be reviewed config paths')
        paths.update(notices)
        if pack_validation.ARMORER_PATH in client_names:
            paths[pack_validation.ARMORER_PATH] = pack_validation.ARMORER_SHA256
        files = {n: archive.read(n) for n in paths}
        pack_validation.need(all(hashlib.sha256(files[n]).hexdigest() == h for n,h in paths.items()),
                     'server config differs from the verified client; review policy first')
        files['manifest.json'] = manifest
        files['modlist.html'] = archive.read('modlist.html')
    files.update(server_overrides)
    excluded = sorted(set(refs['client']) - set(refs['server']))
    files['compose.yaml'] = b'''services:
  minecraft:
    image: itzg/minecraft-server:java21
    environment:
      EULA: "${EULA:?Review Minecraft EULA and set EULA explicitly}"
      TYPE: AUTO_CURSEFORGE
      MEMORY: "${MEMORY:-4G}"
      CF_SLUG: shimae-server-modpack
    ports:
      - "${MC_PORT:-25565}:25565"
      - "${MC_PORT:-25565}:25565/udp"
    volumes:
      - server-data:/data
volumes:
  server-data:
'''
    files['SERVER-REFERENCES.json'] = (json.dumps({'schema_version':1,'version':version,
        'files':list(refs['server'].values()), 'excluded_project_ids':excluded},indent=2)+'\n').encode()
    server_config_notes = '''## Server-only performance configs

The Server Pack ZIP ships `servercore/config.yml`, `servercore/optimizations.yml`,
`c2me.toml`, `DistantHorizons.toml` and `krypton_fnp.yaml` under
`server-overrides/config/`. Client rendering and thread settings are kept
separate in the client installation.

For `itzg/minecraft-server` with `TYPE: AUTO_CURSEFORGE`, extract
`server-overrides/config` next to `compose.yaml`. Add
`- ./server-overrides/config:/config:ro` under the Minecraft service's
`volumes` and `SYNC_SKIP_NEWER_IN_DESTINATION: "false"` under `environment`.
Itzg will copy these files to `/data/config` on startup, overwriting matching
files. You can also copy the contents directly into `/data/config` while
the server is stopped.

Distant Horizons uses `generatorPlan = "DISABLED"` to disable server-side LOD
generation. `synchronizeOnLoad = true` keeps existing LODs syncing to clients.
If you re-enable server-side LOD generation with C2ME 0.4.0-alpha.0.124, set
`useDensityFunctionCompiler = false` under `[vanillaWorldGenOptimizations]`
in `c2me.toml` to avoid the `c2me_opts_dfc` `ClassCastException`.

Chunky 1.4.23 remains omitted after the C2ME chunk load event error in
0.0.6. To pregenerate chunks, temporarily install a compatible pregenerator
JAR on the server during maintenance, run pregeneration and remove the JAR
before reopening the server.

''' if server_overrides else ''
    files['README-SERVER.md'] = f'''# Shimae Server Modpack {version} server setup

1. Extract `compose.yaml` into an empty directory. It uses
   `TYPE: AUTO_CURSEFORGE` and `CF_SLUG: shimae-server-modpack`.
2. Review the Minecraft EULA. If you agree, set `EULA=true` in an `.env`
   file next to `compose.yaml` or in your shell.
3. Run `docker compose up -d`. For TrueNAS, use the Compose YAML in a Custom
   App, set `EULA: "true"` explicitly if you agree, and use persistent storage
   for `/data`. Publish both TCP and UDP on the same host port.
4. Check `docker compose logs -f minecraft` and connect with the matching client.

The installer downloads the latest CurseForge client release, installs the
loader declared in its manifest and checks for updates at server startup.
Itzg's built-in filtering drops client-only mods and shaders. In 0.1.7 it
keeps five optional mods beyond the curated server references. Xaero's Minimap,
Xaero's World Map, YUNG's Menu Tweaks, Atmosfera and Contraption Lights passed
a dedicated-server startup and shutdown test together.

The archive includes the verified client `manifest.json`, `modlist.html`,
reviewed `overrides/` and `SERVER-REFERENCES.json`. The latter records the
curated server references and the project IDs excluded from that list.

{server_config_notes}## Optional settings

- To pin a release, set `CF_FILE_ID` under `environment` to the file ID of
  the CurseForge client release. Change that ID when you want to upgrade.
- If the installer reports files that require a manual download, get the
  listed files from CurseForge in a browser and put them in `./downloads`.
  Add `./downloads:/downloads:ro` to the service's volumes and run
  `docker compose up -d` again.
- The built-in list excludes AppleSkin by default. For server-side hunger
  and saturation sync, add `CF_FORCE_INCLUDE_MODS: "248787"` under
  `environment`.

## Updating the server

Stop the server and back up the world and server configs before updating.
If you used the older ZIP-based Compose setup, adopt the `compose.yaml`
from this archive and carry over your existing `/data` storage, port and
memory settings. When updating an existing Compose file in place, remove the
old `CF_MODPACK_ZIP`, `CF_EXCLUDE_INCLUDE_FILE`, `CF_EXCLUDE_MODS` and
`CF_FORCE_INCLUDE_MODS` entries and the `/pack` mount. The slug setup uses
the built-in filters and fetches updates directly from CurseForge. Start the
server again with `docker compose up -d` and connect with the matching client.

## Upgrading to 0.1.6

0.1.6 pins 224 client references and 200 server references, with 24
client-only references. Waystones2Waypoints2 (w2w2) 2.1.0
(887484 / 7976140) is restored to the server to fix the client disconnect
for the `w2w2:waystone_activated` channel. Both sides add Polymorph
1.1.0+1.21.1 (388800 / 6794589) to let players choose between conflicting
crafting recipes, such as Fluid Tank recipes for Fluid Vessel and Small Filling Tank.

When upgrading from 0.1.5, follow the update steps above and connect with the
matching 0.1.6 client.

## Upgrading to 0.1.5

0.1.5 pins 223 client references and 198 server references. Both sides add
ServerCore 1.5.19+1.21.1 (550579 / 8312220), Krypton FNP (Krypton Reno)
0.2.28.1-1.21.1 (1269169 / 7461802), and create_rns 1.3.1-1.21.1-6
(1370563 / 8729955). ScalableLux is omitted because Sable 2.0.6 declares it
incompatible. Chunky remains omitted because the NeoForge 1.21.1 build is
still 1.4.23, the version removed in 0.0.6.

1. Stop the server and back up the world and server configs. Leave existing
   world generation settings in place.
2. Keep the TCP mapping and add `${{MC_PORT:-25565}}:25565/udp` for Sable, Create
   Aeronautics and Loconautics contraption networking. Allow UDP on the same
   port on the host firewall and any applicable router or TrueNAS port mapping.
3. Keep your tuned `config/c2me.toml` and `config/DistantHorizons.toml`.
   Removing `overrides/config/c2me.toml` lets C2ME retain per-server settings
   across pack updates. `DistantHorizons.toml` is also managed locally outside
   the shipped `overrides/`. Tune C2ME worker threads and Distant Horizons
   generation settings to the host's CPU and available memory.
4. Both packs ship `overrides/config/streamsreflowing.properties` with
   `offloadRegionBuilds=true`. Streams Reflowing sends the world seed to
   participating clients so they can prepare stream regions. If the seed
   must stay private, set `offloadRegionBuilds=false` in the server's
   `config/streamsreflowing.properties` before admitting players and verify
   the setting after any override sync.

## Earlier upgrades

When updating an installation that has Create Coasters, stop the server and
back up the world. Move mods/createcoasters-2.0.jar and the obsolete recipe
pack config/openloader/packs/shimae_coasters/ out of BOTH installations.
Keep Create: Coasters Simulated and Create Big Cannons. Test with a world copy:
Remap IDs replaces placed Create Coasters blocks with air as chunks load.

For 0.1.0, Minecraft 1.21.1 / NeoForge 21.1.266 and 197 server references
are pinned. Match the 210-reference client. Clutter No More is pinned to 3.1.1
on both sides to avoid the Domum Ornamentum 1.0.231 version rejection. All
other MOD pins and overrides are unchanged from 0.0.9. Before updating in
place, stop the instances, back up the world and remove
clutternomore-neoforge-3.1.3-1.21.1.jar from BOTH mods folders. Runtime and
existing-world migration were not tested for 0.1.0.

When updating from 0.0.8 or earlier, also remove any old Thirst Was Reclaimed
or Thirst Was Taken JARs from both sides. Thirst content such as the Sand
Filter may be lost on world load/save.

Since 0.0.8, Create: Tracks 1.0.1 is replaced
by Create: Tracks+ 1.0.6b7 (same mod ID tracks; the existing
config/tracks-server.toml stays valid). Items Displayed 2.0.10, Create:
Ornithopter Glider 1.2.1, Better Days 3.3.6.3 and Streams Reflowing 2.17.5
remain on both sides. New Year's Delight 2.0.2 ships
with newYear mode OFF via newyearsdelight-common.toml. Better Days is set to
a 25-minute day and a 15-minute night via betterdays-common.toml. The 0.0.8
server references excluded Contraption Lights and LambDynamicLights.
Iris, shader and Distant Horizons settings are preserved.
When updating 0.0.7 in place, stop both instances and remove the old
tracks-neoforge-1.21.1-1.0.1.jar from BOTH actual mods folders; the new JAR
is tracks_plus-1.0.6b7.jar. Keep config/tracks-server.toml, world data and
all other pinned mods.

When migrating from 0.0.5 or earlier, Chunky (485681 / 6383261) and Create: Stats & Power
(1511282 / 9287207, mod ID create_stats) are removed from BOTH sides.
VSS (1591852 / 8753475) remains removed. Use a fresh matching client profile
and the new-directory server setup above. Before an in-place update, stop
and back up both instances; remove these obsolete JARs from BOTH actual mods:
  Chunky-NeoForge-1.4.23.jar
  create_stats-1.16.0.jar (also create_stats-1.15.0.jar from older installs)
  vss-0.2.12-neoforge-1.21.1.jar
Only remove these add-ons; retain Create itself and all other pinned add-ons.
Their dedicated config/chunky, create_stats-client.toml, create_stats-common.toml,
vss-client-config.json and vss-server-config.json can be moved aside.
Keep DistantHorizons.toml and preserve all worlds and caches.
Create Stats adds create_stats blocks/items, recipes and persistent data.
Existing panels, electrical machines, doors, helmets and inventory items from
that namespace will lose their provider; loading/saving may discard missing
content. Review a stopped-world backup in an isolated copy before using this
release with an existing world. This validation uses a fresh disposable world.
DH 3.3.3, C2ME, Sable 2.0.6 and the existing DH settings remain pinned.
Client gameplay and production timeout improvements are untested.
The previously supplied NAS NEOFORGE_LOADER_VERSION=21.1.243 differs from this
release manifest's neoforge-21.1.266. Read back the current production Compose
and effective loader before migration; no production Compose was changed here.

Existing world migration is a separate operation: this ZIP contains neither
the world nor server.properties and does not move them. Legacy CURSEFORGE can
run below CF_BASE_DIR (by default /data/FeedTheBeast), while AUTO_CURSEFORGE
installs into /data. Identify the actual working directory and level-name first.
Use a consistent stopped-server copy/snapshot in a separate data directory for
migration validation. Preserve world and private operational settings locally;
install MODs/loader from the manifest instead of carrying old runtime binaries.
Overrides are applied at installation, so compare existing config changes.

The java21 image currently includes a Core API key. If supplying your own, use
CF_API_KEY_FILE and a Docker secret (or a protected environment variable).
A Core API key is different from the author Upload API token: never put the
Upload token in this archive or on the Minecraft server. Image updates can
change installer behavior; record/pin a tested image digest for production.

References:
https://docker-minecraft-server.readthedocs.io/en/latest/types-and-platforms/mod-platforms/auto-curseforge/
https://blog.curseforge.com/server-packs-tutorial/
'''.encode()
    return files


def write_zip(output, files):
    pack_validation.need(not output.exists(), 'use a new server setup output')
    with output.open('xb') as handle, zipfile.ZipFile(handle,'w') as archive:
        for name, content in sorted(files.items()):
            info=zipfile.ZipInfo(name, (2000,1,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644 << 16
            # Stored entries avoid zlib/platform-dependent bytes across reruns.
            info.compress_type=zipfile.ZIP_STORED
            archive.writestr(info, content)


def verify_prepared(server, receipt, client, policy, version, refs, server_overrides=None):
    pack_validation.need(server.is_file() and not server.is_symlink() and
        server.stat().st_size <= pack_validation.MAX_ZIP, 'invalid server setup file/size')
    expected=blobs(client, policy, refs, version, server_overrides=server_overrides)
    with zipfile.ZipFile(server) as archive:
        pack_validation.need(len(archive.infolist()) == len(expected) and
                     set(archive.namelist()) == set(expected), 'unexpected server setup entries')
        for info in archive.infolist():
            pack_validation.need(info.file_size == len(expected[info.filename]) and
                not info.flag_bits & 1 and info.external_attr == 0o100644 << 16 and
                info.compress_type == zipfile.ZIP_STORED and archive.read(info) == expected[info.filename],
                'server setup bytes differ from verified inputs')
    pack_validation.need(receipt.get('schema_version')==1 and receipt.get('version')==version and
        receipt.get('client_sha256')==sha(client) and receipt.get('sha256')==sha(server) and
        receipt.get('size_bytes')==server.stat().st_size and receipt.get('filename')==server.name and
        receipt.get('format')=='manifest-installer-input', 'server receipt identity differs')
