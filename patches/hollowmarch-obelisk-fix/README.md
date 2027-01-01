# Shimae Hollowmarch Obelisk Fix 1.2.0

Minecraft 1.21.1 / NeoForge 21.1.266 / Hollowmarch 1.4.0 向けの専用サーバー用パッチです。サーバーに `shimae-hollowmarch-fix-1.2.0.jar` を追加してください。クライアントへの追加は不要です。

**1.1.0 からの移行**　サーバーを停止し、旧 JAR を配布元とサーバーの `mods/` から退避してから新しい JAR を導入してください。1.2.0 ではオベリスクの探索だけを修正します。旧版に含まれていたレッドストーンの出力更新処理への変更は削除しました。

## オベリスクの探索

Hollowmarch 1.4.0 の `Level.getBlockState` による探索を、ロード済みチャンク内だけの探索に置き換えます。各チャンクを1回だけ取得し、元の実装と同じブロック型で判定します。未ロードのチャンクにあるオベリスクは読み込まれるまで検出しません。

| オベリスク | 走査範囲 | 既定の判定間隔 |
| --- | --- | --- |
| Sea | 各軸 ±5 ブロック | 10 tick |
| Traveler | 各軸 ±3 ブロック | 10 tick |
| Levitation | 各軸 ±1 ブロック | 毎 tick |

Sea と Traveler はプレイヤーのエンティティ ID で走査する tick を分散します。元のクールダウン条件は維持します。既定では次の判定まで最大 9 tick 待つため、範囲を短時間で通過すると効果を受けられない場合があります。`JVM_OPTS` に `-Dshimae.hollowmarchfix.interval=1` を追加すると毎 tick 判定します。

## ビルドと検証

JDK 21 と Gradle 8.14.3 を使い、このディレクトリで `gradle clean test build` を実行します。Hollowmarch 1.4.0 を固定 URL から取得し、SHA-256 を検証してからコンパイルと Mixin の対象検証に使います。成果物は `build/libs/shimae-hollowmarch-fix-1.2.0.jar` です。

GitHub Actions の **Build Hollowmarch Obelisk Fix** でも、JAR とチェックサムを取得できます。`main` で手動実行するときに `release_tag` を指定すると2ファイルを添付した GitHub Release を作成します。空欄なら Actions のアーティファクトのみです。

## itzg/minecraft-server への導入

ホストの `./mods/` に必要な JAR を置き、Compose の `volumes` に `./mods:/mods:ro` を追加します。既に `/mods` をマウントしていれば、そのホスト側ディレクトリを使えます。直接ダウンロードできる URL があれば、既存の項目を保持して `MODS` に追加する方法もあります。[itzg の MOD 設定](https://docker-minecraft-server.readthedocs.io/en/latest/mods-and-plugins/)

再起動後、起動ログに `Hollowmarch obelisk sync chunk load fix active` と走査間隔が表示されることを確認してください。
