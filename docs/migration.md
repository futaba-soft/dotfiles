# 既存マシンを新しい構成へ移す

この手順は設定とエージェント連携だけを移行する。パッケージの更新やOSの初期化は行わない。リポジトリを更新しただけでは、各マシンのMCPの管理対象まで移行したことにはならない。

## 1. 変更内容を確認する

dotfilesのルートで実行する。`profile` はそのマシンで選んでいる構成に合わせる。

```sh
profile=mac  # mac / ubuntu-desktop / omarchy / server
./check.sh --test
python3 lib/link.py "$profile" --plan
python3 agents/config.py "$profile" --plan
python3 agents/mcp.py --plan
```

`--plan` は設定を書き換えない。MCPの値や認証情報は出力せず、対象名と操作を表示する。`CONFLICT` は、既存登録をまだdotfilesの管理対象として引き継いでいないことを意味する。既存値との一致だけでは、自動的に引き継がない。

マシン別ディレクトリは移動しないため、既存の `.local` は同じ場所に残る。ルートの `skills.local.toml` と `mcp.local.toml` も引き続き読む。`agents/` に同名のローカル上書きを置く場合は、ルート側の後に読み、同じ定義名は `agents/` 側を優先する。配布先の一覧は両方の和集合になる。

## 2. HOMEのリンクとCodex設定を移行する

```sh
bash lib/preflight.sh "$profile"
python3 agents/config.py "$profile"
lib/link.sh "$profile"
```

`agents/config.py` は、Codex設定がdotfilesへのリンクなら、現在の内容を保った実ファイルへ置き換える。手動登録したMCP、信頼設定、モデル設定も保持する。すでに実ファイルなら変更しない。管理外のリンクは自動的に外さない。

HOMEへのリンクは同じ元ファイルなら張り直さない。実ファイルの `.local` は維持し、それ以外の既存ファイルを置き換える場合は `~/.local/state/dotfiles/backups/` に退避する。`bins.local` が指定するコマンドは共通コマンドより優先する。

## 3. スキルを移行する

```sh
python3 agents/skills.py update --missing
python3 agents/skills.py apply --plan
python3 agents/skills.py apply
```

最初のコマンドは、新しい保存先を用意する。旧保存先に版がある場合は同じcommitを引き継ぎ、まだ取得していないリポジトリだけネットワークから取得する。旧checkoutに手元の変更があれば、その変更を残して停止する。次の2つは配置を確認・適用する。新保存先への切り替え後は、従来どおりシェル起動時に1日1回内容を更新する。

古いnpx版でコピーされたスキルが残っている場合は、通常の適用では競合になる。`~/.agents/.dotfiles-managed-skills.json` に記載された対象を確認し、引き継ぐ場合だけ次を実行する。

```sh
python3 agents/skills.py apply --migrate-legacy
```

配置先のスキルが取得済みであることを確認してから、既存コピーを `~/.local/state/dotfiles/backups/skills-*/` に退避する。宣言されていない旧スキルや旧管理ファイルは自動削除しない。

## 4. MCPの管理対象を明示して引き継ぐ

旧ファイル `~/.agents/.dotfiles-managed-mcp.json` は、エージェントを区別していない。その一覧から新しい所有権を推測しない。`--plan` の対象と実際のユーザー設定を確認し、dotfilesで管理する項目だけ指定する。

例えばCodexの `todo` とClaudeの `todo` を管理する場合:

```sh
python3 agents/mcp.py --adopt codex:user:todo --adopt claude:user:todo
python3 agents/mcp.py --plan
python3 agents/mcp.py
```

`--adopt` は管理対象の記録だけを追加し、MCPの定義は変更しない。存在しないユーザー登録は引き継げない。まだ登録していない項目は、通常の適用で新規登録する。

宣言にない項目を引き継ぐと、次の適用では削除対象になる。対象名と宣言を合わせて確認する。

現在の公開宣言ではCodexに `chrome-devtools`・`legacy`・`playwright`・`todo`、Claudeに `todo` を配布する。この一覧全体を無条件に引き継ぐコマンドは用意しない。別範囲の同名登録や、各エージェントが自動提供するサーバーも変更しない。

CLI変更後、管理記録の保存前に異常終了した場合も、対象を再確認して `--adopt` で記録を復旧できる。破損した管理ファイルは削除してやり直す前に退避し、実際の登録を確認する。

## 5. アプリの移動と互換リンクを確認する

| 旧パス | 新しい編集場所 |
|---|---|
| `skills.toml` / `mcp.toml` | `agents/` |
| `lib/link-skills.py` / `lib/link-mcp.py` | `agents/skills.py` / `agents/mcp.py` |
| `shared/skills/` 内のSKILL.md | `agents/skills/` |
| `shared/bin/` 内のコマンド | `shared/home/.local/bin/` |
| `shared/vscode/` 内のファイル | `integrations/vscode/` |
| `shared/installers/` 内の処理 | `integrations/legacy/`・`todo/`・`zmm/` |
| `shared/legacy-source.env` / `shared/legacy.md` | `integrations/legacy/source.env` / `README.md` |
| `lib/nvim.sh` | `integrations/nvim/install.sh` |

旧パスにはファイル単位の互換リンクを残している。旧ディレクトリ全体をリンクへ置き換えないため、同じ場所にある未追跡ファイルを巻き込まない。既存のVS Code設定へのHOMEリンクも引き続き利用できる。今後配置し直す場合は `integrations/vscode/install.sh` を使う（拡張のインストールも実行する）。

旧Pythonスクリプトも呼び出せるが、`lib/link-skills.py` の引数なし実行は**配置だけ**になった。内容の更新には `agents/skills.py update` を使う。

## 互換処理を削除できる条件

各構成の運用対象マシンで、次を確認してから旧リンク・旧スナップショットを削除する。使っていない構成は、その旨を記録する。Gitの変更だけでこの確認を完了扱いにしない。

| 構成 | HOME・`.local` | スキル | MCP | 確認日 |
|---|---|---|---|---|
| Mac（作業機） | 反映済み・再適用時の差分なし | 反映済み・再適用時の差分なし | 既存5件を引継ぎ済み・設定内容は維持 | 2026-12-01 |
| Ubuntu Desktop | 未確認 | 未確認 | 未確認 | — |
| Omarchy | 未確認 | 未確認 | 未確認 | — |
| Server | 未確認 | 未確認 | 未確認 | — |

旧パスを参照するHOMEリンクが残っていないこと、未追跡ファイルを引き継いだこと、private CLIを明示導入できることも確認する。旧スキル保存先や過去の版の削除は別作業とし、今回の適用処理では行わない。

作業機のMacでは、VS Codeの設定・キーバインドへのリンクも `integrations/vscode/` へ切り替えた。既存の個別設定とCodex・Claudeの設定内容は、反映前後のハッシュが一致することを確認している。他のマシンの確認が終わるまで、互換リンクは残す。
