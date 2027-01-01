# Shimae Hollowmarch Obelisk Fix

Minecraft 1.21.1、NeoForge 21.1.266、Hollowmarch 1.3.0 でビルドした専用サーバー向けのパッチ MOD です。サーバーに JAR を追加すれば使えます。

Hollowmarch 1.3.0 の Sea、Traveler、Levitation オベリスクは、プレイヤー周囲のブロックを `Level.getBlockState` で取得します。走査範囲が未ロードのチャンクにかかると、サーバースレッドで同期チャンクロードが発生し得ます。このパッチはロード済みチャンクだけを取得し、チャンクごとに 1 回の取得で範囲内を走査します。検出条件は元の実装と同じブロック型の一致です。

| オベリスク | 走査範囲 | 起動時の既定の間隔 |
| --- | --- | --- |
| Sea | 各軸 ±5 ブロック | 10 tick |
| Traveler | 各軸 ±3 ブロック | 10 tick |
| Levitation | 各軸 ±1 ブロック | 毎 tick |

Sea と Traveler はプレイヤーのエンティティ ID で走査する tick を分散します。元のクールダウン条件は引き続き適用されます。既定値では、クールダウン終了後や範囲に入ってから次の判定まで最大 9 tick 待つ場合があります。

1.1.0 では、コンパレーターなどへの出力更新に使う `Level#updateNeighbourForOutputSignal` も修正します。1 ブロック先と 2 ブロック先を調べる際、サーバーでは未ロードのチャンク内のブロックを空気として扱い、同期チャンクロードを防ぎます。ロード済みチャンクでは元のブロック取得処理を呼び出します。

## ビルド

JDK 21 と Gradle 8.14.3 を使い、このディレクトリで実行します。

```sh
gradle clean test build
```

初回は、Gradle が NeoForge と Minecraft の開発用アーティファクトを取得します。Hollowmarch 1.3.0 は固定 URL から `build/dependencies/` にダウンロードし、SHA-256 を検証してからコンパイルと Mixin の対象検証に使います。成果物は `build/libs/shimae-hollowmarch-fix-1.1.0.jar` です。

GitHub Actions の **Build Hollowmarch Obelisk Fix** でも、JAR とチェックサムを取得できます。`main` で手動実行するときに `release_tag` に専用のタグ名（例 `hollowmarch-fix-v1.1.0`）を指定すると、2 ファイルを添付した GitHub Release を作成します。空欄なら Actions のアーティファクトのみです。

## itzg/minecraft-server への導入

Hollowmarch 1.3.0 が導入済みのサーバーに、次のいずれかの方法でパッチ JAR を追加して再起動します。

- ローカル JAR を使う場合は、ホストの `./mods/` に JAR を置き、Compose の `volumes` に `./mods:/mods:ro` を追加します。既に `/mods` をマウントしていれば、そのホスト側ディレクトリを使えます。
- GitHub Release などで配布する場合は、パッチ JAR を直接取得できる URL を `MODS` に追加します。既存の `MODS` の項目は保持します。[itzg の MOD 設定](https://docker-minecraft-server.readthedocs.io/en/latest/mods-and-plugins/)

起動ログの 1 行に、オベリスク走査修正と Sea・Traveler の走査間隔、および `Level#updateNeighbourForOutputSignal` の未ロードチャンク対策が表示されます。Sea と Traveler の間隔を変更する場合は、`JVM_OPTS` に `-Dshimae.hollowmarchfix.interval=20` などを追加します。`1` は毎 tick の判定です。[itzg の JVM 設定](https://docker-minecraft-server.readthedocs.io/en/latest/variables/#jvm-options)
