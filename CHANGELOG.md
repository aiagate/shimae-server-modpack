# Changelog

## 未リリース

- クライアントとサーバーの両方に Functional Storage 1.5.8 と前提 MOD の Titanium 4.0.58（ベータ版）を追加しました。

## 0.2.0

- Tom's Simple Storage の設定 `toms_storage-server.toml` を追加し、Basic Inventory Hopper の搬送クールダウンを `basicHopperCooldown = 2` で既定の10ティックから2ティックに短縮しました。
- MOD の競合を解消するため、クライアントとサーバーの両方から Saturn 0.1.5（670986 / 6139965）を削除しました。
- 上書き更新では、クライアントとサーバーの `mods/` に残っている `saturn-mc1.21.1-0.1.5.jar` を削除してください。
- MOD とシェーダーを52件更新しました（両側共通44件・クライアント専用8件、うち安定版49件・既存の beta 系列3件）。
- 両側共通では、Sable 2.0.7、ModernFix 5.29.2、Hollowmarch 1.4.0、Sophisticated Storage 1.6.33・Backpacks 3.26.30・Core 1.5.56、Supplementaries 4.1.10、Moonlight Lib 3.9.12 を更新しました。Create 系では Dragons Plus 1.11.10、Immersive Tacz Integration 1.8、Electro Energetics 1.1.5、Pipes'n Physics 3.4.0、Aeronautics 向けアドオンなどを更新しました。
- クライアント専用では Sodium 0.8.15、Solas Shader V3.10、Complementary Shaders - Unbound r5.10.1 などを更新しました。Create: Loconautics 0.1.5BETA、MezzConfig 0.7.6、Sound Physics Remastered 1.5.5 は beta 系列での更新です。
- Clutter No More 3.1.1、Create Deco 2.1.3、NeoForge 21.1.266 を維持します。上書き導入時は、更新対象の MOD の旧 JAR を対象側の `mods/` から退避してから導入してください。

## 0.1.9

- ServerCore（`config.yml`、`optimizations.yml`）、C2ME、Distant Horizons、Krypton FNP の負荷対策設定を `pack/server-overrides/config/` に追加しました。Server Pack ZIP の `server-overrides/config/` に収録し、クライアント ZIP には含めません。
- クライアント・サーバーの両方で Distant Horizons を 3.4.0 から 3.5.0（508933 / 10567583）に更新しました。C2ME は NeoForge 1.21.1 向けの最新版 `0.4.0-alpha.0.124+1.21.1` を維持します。
- `DistantHorizons.toml` で `generatorPlan = "DISABLED"` を設定し、サーバー側の LOD 生成時に `c2me_opts_dfc` の `ClassCastException` で低速な処理に切り替わる問題を回避します。`synchronizeOnLoad = true` で既存 LOD の同期を維持します。
- 共通設定に `immersive_gateways.json` を追加し、ポータルの自動生成を無効化しました。既存ワールドの地形生成に使う設定キーは維持し、`streamsreflowing.properties` に負荷対策の設定を追加しました。
- Chunky の NeoForge 1.21.1 対応版は引き続き 1.4.23 のため、0.0.6 で除外した構成を維持します。

## 0.1.8

- CBC Advanced Technologies の重機関砲発射時に起きるクラッシュ対策として、クライアントとサーバーの両方に Advanced Rocket Technologies 1.2.0.86（1603954 / 10578606）を追加しました。新しい弾薬や発射装置も含まれます。旧 CBCAT Fix を手動で導入している場合は、更新前に旧 JAR を退避してください。

## 0.1.7

- サーバー用 `compose.yaml` テンプレートとドキュメントを、`CF_SLUG: shimae-server-modpack` のみで動作する `AUTO_CURSEFORGE` 構成へ刷新しました（`CF_MODPACK_ZIP`・`CF_EXCLUDE_MODS`・`CF_FORCE_INCLUDE_MODS`・`CF_EXCLUDE_INCLUDE_FILE` の手動管理が不要になります）。
- MOD 固定参照（クライアント224件・サーバー200件）および設定ファイルは 0.1.6 から変更ありません。

## 0.1.6

- Waystones2Waypoints2 2.1.0（887484 / 7976140）をサーバーに戻し、必須チャンネル `w2w2:waystone_activated` によるクライアントの切断を修正しました。
- 両側に Polymorph 1.1.0+1.21.1（388800 / 6794589）を追加し、競合するクラフトレシピの作成結果を選べるようにしました。固定参照はクライアント224件・サーバー200件（クライアント専用24件）です。
- 0.1.5 から更新する場合は、サーバー用 ZIP を差し替え、Compose の `CF_EXCLUDE_MODS` から `887484` を削除して `CF_FORCE_INCLUDE_MODS` に `388800` と `887484` を追加してください。
- クライアント専用 MOD の必須ネットワークチャンネルを CI で検査します。

## 0.1.5

- 高速移動時の負荷対策として、両側に ServerCore 1.5.19+1.21.1 と Krypton FNP 0.2.28.1-1.21.1 を追加。`create_rns` 1.3.1-1.21.1-6 も追加し、固定参照はクライアント223件・サーバー198件になりました。
- C2ME の設定を配布対象から外し、上書き更新時に各環境の CPU に合わせた設定を維持できるようにしました。
- Streams Reflowing の `offloadRegionBuilds` を有効化し、参加クライアントにストリーム領域の準備を分担させます。参加クライアントにワールドシードが送信されるため、非公開にする場合はサーバーの `config/streamsreflowing.properties` で `offloadRegionBuilds=false` を指定してください。
- Sable 系の乗り物通信向けに、サーバー用 Compose で TCP と同じポート番号の UDP も公開します。上書き更新ではサーバーを停止してワールドをバックアップし、同梱の `README-SERVER.md` に従って Compose を更新してください。

## 0.1.4

- TaCZ 1.2.0-hotfix2 と Apotheosis Modern Ragnarok 8.1.1 を追加。Create の機械式クラフターで 9mm、5.56×45mm、7.62×39mm、12ゲージの弾薬を製造できます。
- Create Armorer 1.2.0.2 と Create: Immersive Tacz Integration 1.7 を追加。両側の `tacz/` にガンパックを同梱します。別版を手動で導入している場合は旧版を退避してください。現行のガンパックにない装備のレシピ4件は無効化しています。
- Create Stuff 'N Additions 2.1.5a と Create Diesel Generators 1.3.16 を追加。
- Wither Reincarnated のウィザーの体力を600から300に変更し、各攻撃のダメージと盾の無効時間を引き下げました。

## 0.1.3

- Create Big Cannons の `pitch_contraption` から降りる際のクラッシュを回避するため、クライアント・サーバーの両方から Create Coasters 2.0 と専用レシピを除外しました。Create Big Cannons と、別 MOD の Create: Coasters Simulated は維持します。
- 上書き更新では、サーバーを停止してワールドをバックアップし、両側の `mods/createcoasters-2.0.jar` と `config/openloader/packs/shimae_coasters/` を退避してください。まずワールドのコピーで降車を確認してください。旧 Create Coasters の設置済みブロック4種は、チャンク読み込み時に [Remap IDs の設定](pack/overrides/config/remapids/remaps/createcoasters.json)で空気に置換されます。アイテムやブロックエンティティのデータは移行しません。

## 0.1.2

- Minecraft 1.21.1 / NeoForge 21.1.266 向けに、両側共通の MOD 36件とクライアント専用の MOD 2件を更新。Create Aeronautics 1.3.3、Distant Horizons 3.4.0、JEI 19.76.1.484 などを収録。
- Let It Walk! を 1.0.0 に更新。両側に必須依存の DashPanels 2.1 と、JEI 用の MezzConfig 0.7.1 を追加。上書き更新時は各 MOD の旧版 JAR を退避し、クライアントとサーバーの構成を揃えてください。
- Clutter No More は 3.1.4 でも Domum Ornamentum 1.0.231 と競合するため、両側で 3.1.1 を継続。
- DashPanels 2.1 が Fancy Tab Sections 6.0 経由で同梱する wdUtils 1.2 に、宣言された Access Transformer ファイルが欠落しています。公式 JAR のままで専用サーバーの起動、操作卓の設置、ワールドの保存を確認済みです。
- クライアントとサーバーで Tracks+ を Bits ’n’ Tracks Community Edition 3.0.4 に置換。Bits ’n’ Bobs を 2.3.5 に更新し、Azimuth API 1.4.10 と Strut Your Stuff 1.3.1 を追加。
- Bits ’n’ Bobs 2.3.5 と競合する TFMG 1.2.0、および TFMG の Sable 連携を除外。既存ワールド向けに Remap IDs 2.1.0 と TFMG の自然生成ブロック14種の置換設定を追加。

## 0.1.1

- Carry On の `forbiddenTiles` に Create 系アドオン 46 件を追加。`simulated:*`、`aeronautics:*`、`railways:*`、`tfmg:*` など `create` で始まらない mod ID のブロックが持ち上げ可能だった問題を修正しました。
- クライアント専用の設定ファイル（JEI・Jade・Xaero・Sodium・Iris など）をサーバーパックから除外し、`overrides/config/` を整理しました。MOD の追加・削除はありません。

## 0.1.0

- クライアント・サーバーともに、[Clutter No More 3.1.1](https://www.curseforge.com/minecraft/mc-mods/clutternomore/files/9397567) に戻し、3.1.3が Domum Ornamentum `1.0.231` を版指定で拒否する起動エラーに対処しました。
- 上書きする場合は両側の `mods` に `clutternomore-neoforge-3.1.3-1.21.1.jar` を残さないでください。3.1.2で追加されたDomum Ornamentum向けの連携修正は含みません（[瓦の形状変更に関する既知の問題](https://github.com/Monad-Modding/ClutterNoMore/issues/83)）。

## 0.0.9

- クライアント・サーバー両方から Thirst Was Reclaimed 3.0.7（884742 / 9593285）を削除。専用設定、JEIの表示順の項目、Sand Filterの船体設定も収録しません。
- 上書き導入時は、停止・ワールドのバックアップ後に両側の `mods` から `ThirstWasReclaimed-1.21.1-3.0.7.jar` を退避してください。Sand Filterなど同MODのブロック・アイテムは移行時に失われる可能性があります。

## 0.0.8

- Create: Tracks 1.0.1（1519765 / 7968280）を Create: Tracks+ 1.0.6b7（1548863 / 9185485）へ両側で置換。mod IDは同一の `tracks` で、既存 `config/tracks-server.toml` をそのまま使用します。上書き導入時は旧JAR `tracks-neoforge-1.21.1-1.0.1.jar` を両側から退避してください。
- Items Displayed 2.0.10、Create: Ornithopter Glider 1.2.1、Better Days 3.3.6.3、Streams Reflowing 2.17.5、Clutter No More 3.1.3をclient/server両側へ追加。
- New Year's Delight 2.0.2は既存参照のまま、`newyearsdelight-common.toml` で newYear mode を OFF に固定。季節コンテンツは自動では発生しません。
- Better Days は `betterdays-common.toml`（WhiteNoise設定）で昼25分・夜15分（20TPS・睡眠なし換算）を指定。睡眠の挙動は既定のまま変更しません。

## 0.0.7

- Simulated Copycats 1.3.2、Loconautics 0.1.3BETA、Coasters Simulated 0.1.6、Let it Walk! 0.1.5 Betaを追加。既存Create Coasters 2.0は維持。
- client専用でContraption Lights 1.6.0とLambDynamicLights 4.8.11+1.21.1を追加。LAMB方式を指定し、Iris・shader・DH設定を保持。shaderpack使用中の色光には制約があります。

## 0.0.6

- NeoForge を 21.1.266 へ更新（Minecraft 1.21.1 維持）。
- 0.0.5からMOD 48件を更新し、Cool Rainをクライアント専用へ修正。Cristel Libの構造物設定を補完し、既存の生成頻度を維持します。
- Chunky、Create: Stats & Power、VSSを両側から除去。Create本体・他アドオン・Distant Horizons設定を維持します。
- 上書き導入では廃止JARを両側から退避し、全員のloaderを21.1.266へ揃えてください。Create Stats由来の既存コンテンツは提供元を失うため、worldのバックアップが必要です。

## 0.0.5

- Thirst Was Taken 2.1.5 を Thirst Was Reclaimed 3.0.6 に置換し、Jade 15.10.6 の流体表示時に発生する既知の Mixin 競合を除去。
- Thirst の設定を後継版に合わせて調整。クライアント・サーバーとも 0.0.5 に更新し、旧 Thirst と併用しないでください。

## 0.0.4

- Create: Design n' Decor 2.2b と Create Coasters 2.0 を追加。
- Coasters の Booster / Speed Limiter / Seat Locker にサバイバル用クラフトレシピを追加。
- OpenLoader 21.1.5 と Prickle 21.1.11 を追加し、レシピデータパックを全ワールドへ自動適用。
- JEI で通常のCreativeタブに載らないアイテムも検索対象に追加。

## 0.0.3

- クライアントの MOD 88 件（サーバー共通 84 件）を更新。
- Aeronautics と同梱コンポーネント、依存ライブラリを更新。
- Quark と Supplementaries を更新。

## 0.0.2

- クライアント用の CurseForge manifest ZIP とサーバー用の Server Pack を配布。
- Docker / AUTO_CURSEFORGE によるサーバー導入に対応。

## 0.0.1

- Minecraft 1.21.1 / NeoForge 21.1.243 向けの初版を追加。
- 各 MOD の固定参照と設定を同梱。
- Apotheosis / Enchanting の連携設定を追加。
