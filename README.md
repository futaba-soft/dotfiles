# dotfiles

Mac / Ubuntu デスクトップ / Omarchy / Linux サーバーの設定を 1 つの規約で管理する。

## 構造

```text
dotfiles/
├── init.sh / setup.sh / check.sh / genlocal.sh
├── mac/・ubuntu-desktop/・omarchy/・server/
│   ├── home/          # マシン別の HOME 配置
│   └── *.sh           # OS・用途別のセットアップ
├── shared/home/       # 共通設定と .local/bin のコマンド
├── agents/            # スキル・MCPの宣言、配置、更新
├── integrations/      # nvim・VS Code・Legacy・Todo・ZMMの導入
├── lib/               # 構成選択・リンクなどの共通処理
├── tests/
└── docs/
```

`lib/link.sh` は共通設定とマシン別設定を先に合成し、最終的なリンクだけを反映する。
同じ配置先ではマシン別設定が優先し、同じリンクの再作成はしない。
Codexの設定はCLIも書き換えるため、`agents/config.py` が初期値の供給と既存リンクの解除を担当する。

初回に選んだ構成を `~/.config/dotfiles/machine` に保存する。MacとOmarchyは自動判定できるが、
Ubuntuでは用途を選ぶため `./init.sh server` または `./init.sh ubuntu-desktop` と指定する。
マシン別ディレクトリと非公開の `.local` の置き場所は維持する。

- [構成・設定の管理方針](docs/architecture.md)
- [既存マシンの移行手順](docs/migration.md) — MCPの管理対象は一度明示して引き継ぐ

旧スクリプト・設定にはファイル単位の互換リンクを残している。新しい編集場所は上記ディレクトリを使う。
構文・宣言の検査は `./check.sh`、回帰テストを含む検査は `./check.sh --test`。

## どこに何を書くか

| 内容 | 置き場 |
|---|---|
| 全マシン共通 | `shared/home/` |
| マシン種別ごと | `<machine>/home/` |
| そのマシンだけ・非公開 | 同じ場所にファイル名 `.local` で置く |

`*.local` は .gitignore と pre-commit フックで git の外に保たれ、link は普通のファイルと同じ扱い。

- `<machine>/home/.zshrc.local` — `.zshrc.common.zsh` の最後に source される
- `<machine>/home/.gitconfig.local` — `.gitconfig` の include で読まれる
  (※ **機微な git 名義は private companion が `~/.gitconfig.local` を上書き供給**する。下記「機微設定」節)
- SSH 設定・鍵は `<machine>/home/.ssh/` に置き、このディレクトリ配下は git 管理しない
  (※ **実 SSH 鍵・`~/.ssh/config.local` は private companion が 1Password から供給**する。同節)

> `.local` / `genlocal.sh` は **非機密のローカル上書き専用**。実鍵・git 名義・sops など機微な設定は
> dotfiles ではなく private companion(`futaba-soft/bootstrap`)が供給する(下記「機微設定」節)。

`*.local` の生成: `.zshrc.local` / `.gitconfig.local` などは `./genlocal.sh` が作る。任意の
ファイルは `./genlocal.sh <file>` で隣に `.local` を作れる(読み込む仕組みは公開側に書くこと)。
除外は各層の `.genlocalignore`。一覧: `git ls-files --others --ignored --exclude-standard | grep '\.local'`

## 機微設定(private companion = `futaba-soft/bootstrap`)

公開できない機微設定 — 実 SSH 鍵 / git 名義(`~/.gitconfig.local`・`~/.gitconfig-work.local`)/
`~/.ssh/config.local` / sops の age 鍵 — は **この public repo には置かない**。正本は **1Password**、
別の **private repo [`futaba-soft/bootstrap`]** が `install.sh` で `$HOME` に配置する
(repo が持つのは op:// 参照と生成レシピだけで、鍵の実体は入らない)。

- 上の `.local` / `genlocal.sh` は **非機密のローカル上書き専用**。
- 機微な `.gitconfig.local` / `.ssh` 系は **bootstrap が正**(`install.sh` が既存を退避して `$HOME` へ上書き配置)。
- 前提: 1Password CLI(`op`)にサインイン済みであること(私鍵取得時に承認が入る)。

Mac・omarchy・serverのSSHクライアントはAES-256-GCMを優先し、AES-128を候補から外す。
互換性のため、ChaCha20-Poly1305（256ビット鍵）とAES-256-CTRも許可する。
公開鍵認証の署名方式と鍵交換方式は、この暗号設定とは別に接続先と合意する。

→ 新マシンは **① dotfiles(`init.sh` → `setup.sh`) → ② `futaba-soft/bootstrap`(`install.sh`) → ③ dotfilesの`integrations/legacy/install.sh`** の順に実行する。CLIのソース取得はSSH設定後に行う。

## セットアップ

MacでCommand Line Toolsが未導入なら、先に `xcode-select --install` を実行して完了を待つ。
Ubuntuなどで標準のPythonが3.11未満の場合は、エージェント設定を反映する前にPython 3.11以上を用意する。

```sh
# Linux のみ
sudo apt update && sudo apt install -y git curl zsh python3

# 初回は HTTPS で clone(SSH 鍵はこの後で用意するため)。SSH 化は鍵設定後に remote を張り替える。
ghq get https://github.com/futaba-soft/dotfiles
cd ~/workspace/github.com/futaba-soft/dotfiles && ./init.sh
```

omarchy(Arch + Hyprland)は `./init.sh` で自動判定される。`init.sh` が `omarchy update` → pacman/AUR のパッケージ・
xremap 用の uinput・pkexec 認証の保持・default shell(zsh)を設定するので、**一度 logout/login してから `./setup.sh`**
(詳細は下「omarchy プロファイル」節)。

ubuntu-desktop は初回のみ `./init.sh ubuntu-desktop` で機種を明示し、mozc に `ubuntu-desktop/mozc.txt` を import して再起動。

基本セットアップを実行する。この段階では Legacy の private ソースを取得しない。
設定のリンクにはPython 3.9以上、スキル・MCPの管理にはPython 3.11以上が必要。パッケージ一覧にもPythonを含めている。

```sh
./setup.sh
```

続いて `futaba-soft/bootstrap` の `install.sh` で SSH 設定・鍵を配置する
(取得方法・前提は bootstrap の手順に従う。詳細は上「機微設定」節)。
その後、dotfiles のディレクトリに戻って CLI を導入する。

```sh
./integrations/legacy/install.sh
legacy --version
```

固定ソースの取得条件と現在の検証範囲は [Legacy CLI の導入](integrations/legacy/README.md) を参照する。

### ZMM（Rust / Souther）

Mac の `brew bundle --global` は Rust、ffmpeg、Java（Souther のビルド用、25以上）を用意し、Souther 0.5.0 は mise が入れる。Java 17 / sbt は通常の ZMM 用依存から外した。すでに導入済みのパッケージや旧 Scala 配布物は削除しない。

```sh
ghq get https://github.com/futaba-soft/zmm
# Souther の native backend は、ZMM の bin/build-model が初回に取得する。
./integrations/zmm/install.sh
zmm --version
```

既定の checkout は `~/workspace/github.com/futaba-soft/zmm`。別の配置や worktree は `--repo DIR`（または `ZMM_REPO`）で指定する。ビルド・配置・モデルのロード検証・旧コマンドの退避は ZMM の `scripts/install-local` に委譲し、dotfiles は実行用 wrapper を上書きしない。`setup.sh` ではリポジトリ取得やビルドを自動実行せず、上記コマンドで明示的に導入・更新する。checkout の更新は利用者が行う。

検証済みバイナリから切り替える場合は次のように実行する。この場合 Java / Maven / Rust は不要で、既存の `target/` や `build/` も更新しない。

```sh
./integrations/zmm/install.sh --from /path/to/target/release
```

`~/.local/bin/zmm` は `~/.local/lib/zmm/releases/` の実行ファイルを参照する。旧コマンドは `~/.local/lib/zmm/backups/` に保持され、配置先は `ZMM_BIN_DIR` / `ZMM_INSTALL_ROOT` で変更できる。ignore 対象の MP3・キャッシュ・DB・旧 `target/universal/stage/` を削除する処理はない。

server は `./init.sh server` の後、**docker group と default shell(zsh)を反映するため一度 logout/login**
してから `./setup.sh` を実行する。

## Mac の Tailscale

公式 Standalone 版を `mac/home/.Brewfile` の `tailscale-app` cask で管理する。
新規セットアップでは `./setup.sh` がインストールする。`greedy: true` により、
アプリに自動更新機能があっても `brew bundle --global` 実行時の更新確認に含める。

手動インストール済みの Mac では、最初に同じ公式 `.pkg` を Homebrew 経由で
インストールして管理下に入れる。インストーラーが求める管理者認証を行う。

```sh
brew install --cask tailscale-app
```

以後、Tailscale だけを更新する場合:

```sh
brew update
brew upgrade --cask --greedy tailscale-app
tailscale version
```

バージョンは固定せず、Homebrew が配布する安定版を使う。日常の自動更新は
Tailscale アプリの設定で有効にする。tailnet へのログイン・ACL・認証情報は管理画面で扱う。

## server プロファイル

devcontainer を前提にした Linux server 用の構成。設計:

- **プロジェクトの言語 toolchain は各 repo の devcontainer が持つ**(ローカルでも CI/クラウドでも同一環境)。
  プロジェクトのビルドにはhostの言語環境を使わず、**`dcx`(= devcontainer up/exec/shell の薄いラッパ)で container 内実行**する。
  例: `dcx up` → `dcx -- <test コマンド>` / `dcx shell`。devcontainer が無い repo では `dcx` は exit 2。
- **host の Node はCLIやMCPの実行用**。`server/languages.sh` はdevcontainer CLIを導入する。個人用のGo・Rust・Souther等はmiseで管理する。
- **host の nvim は汎用編集のみ**。project の LSP/formatter/test/build は container 側(= `dcx`)。
  そのため `FUTABA_SOFT_NVIM_PROFILE=host` を export する(設定側でこの値を見て Mason 自動導入等を抑止する想定)。
- ツール(node/neovim/herdr/lazygit/lazydocker/delta/ghq/starship)は **mise** が管理する。
  version は `server/home/.config/mise/config.toml` に固定し、`mise.lock` が backend/hash を pin する
  (更新は `mise outdated --bump` → `mise upgrade --interactive --bump` → 差分を commit)。mise 本体だけ `server/tools.env` に pin+sha し
  `server/installers/mise.sh`(+ `lib/install-release.sh`)が導入する。devcontainer CLI は npm(mise の node)。
  host の go/rust/Souther と Souther 用 JDK 25 は個人 host 開発用(プロジェクトの言語は devcontainer 側)。
- **Docker は rootful + docker group**。docker group は実質 root 権限であることに留意。

## Cosense CLI

[cosense-cli](https://github.com/helpfeel/cosense-cli) は、server の
`server/home/.config/mise/config.toml` と `mise.lock` でバージョンを固定する。
付属の `cosense` skill は `agents/skills.toml` で宣言し、`agents/skills.py` で
Codex と個人 Claude に配布する。`./setup.sh` で両方が導入される。

既存の server 環境に反映する場合:

```sh
mise install -C "$HOME" npm:@helpfeel/cosense-cli
python3 agents/skills.py update --missing
python3 agents/skills.py apply
cosense --help
```

初回の認証は、ターミナルで `cosense login https://scrapbox.io` を実行し、案内に従って
トークンを入力する（別のサーバーなら URL を置き換える）。認証情報は
`~/.cosense/settings.json` に保存され、dotfiles には置かない。
他のマシンで使う場合は、Node 24 以上と CLI をそのマシンのツール管理設定に追加する。

## omarchy プロファイル

Omarchy は「ドライバ等が整った Arch」として使い、見た目と操作は持ち込まない構成。

- **ショートカット**: `hypr/hyprland.lua` は `default.hypr.omarchy` を読まず、binding と looknfeel・テーマ色を除いた部品だけを読む
  (Omarchy 更新で `default/hypr/omarchy.lua` に部品が増えたら追従すること)。`hypr/bindings.lua` に GNOME 寄りの最小限だけ張る
  (Super+文字 は xremap の Emacs 風移動に使うため避ける)。ランチャーは Vicinae(Alt+F)。
- **見た目**: Hyprland・ghostty・starship・GTK は各ツール素の初期設定(ダークモード、余白 0、アニメーション off、壁紙なし)。
  壁紙は shell.json の `disabledPlugins` で Omarchy の background プラグインを止めている。`omarchy theme set` は GTK 等を上書きするので使わない。
- **ワークスペース**: 1・2 の 2 つだけ。バー表示は自作の `omarchy/plugins/futaba-soft.workspaces`(`omarchy.workspaces` の clone)。
- **キー**: xremap(`xremap-hypr-bin`、user service)。日英切替は単独押しのみ(右 Alt=日本語 / 左 Cmd=英語)。
- **日本語入力**: fcitx5 + Hazkey(azooKey の変換エンジン)。`hazkey/config.json` で自動変換(ライブ変換)を常時、
  入力中の予測ポップアップは無効(Space で候補一覧)。fcitx5 の profile/config は fcitx5 が書き戻すため link せず、未設定時だけ生成する。
  ghostty だけ `GTK_IM_MODULE=fcitx`(systemd drop-in)で候補位置を合わせている。Claude Code の入力欄は Claude Code 側の制約で候補がずれる(Ctrl+G で $EDITOR に逃がす)。
- **SSH / 機微設定**: `~/.ssh/config` はこの repo、鍵と `config.local` は bootstrap。bootstrap の前に 1Password アプリにサインインし、
  設定 → 開発者 →「1Password CLI と連携」を有効にする。ssh-agent は openssh の user unit。
  `lib/link.sh` は実ファイルの `*.local`(bootstrap が置く `~/.gitconfig.local` 等)を上書きしない。
- **nvim**: 本体は Omarchy 同梱。`omarchy/editor.sh` が nvim-user-v6 を `~/workspace/futaba-soft/` に clone し、Omarchy の LazyVim を退避して link する。

## メモ

- nvim 設定は別リポジトリ([nvim-user-v6](https://github.com/futaba-soft/nvim-user-v6))。
  server は nvim 本体を **mise** で、設定を `server/editor.sh` が **commit 固定**で取得する(他マシンは `integrations/nvim/install.sh`)。
- フォントはコミットせず `ubuntu-desktop/fonts.sh` が Release から取得する
- vscode の拡張一覧はマニフェスト。現状で固定し直すには `integrations/vscode/install.sh --freeze`

## Todo Manager CLI / MCP

`todo` はkinjitoの共有DBへ接続するCLI。CodexとClaude Codeには `agents/mcp.toml` の `[all]` から登録する。
`init.sh` はコマンドへのリンクを配置し、`setup.sh` はMCPを登録する。既存登録は移行手順で管理対象を引き継ぐ。privateソースの取得・ビルドは明示的に行う。

```sh
integrations/todo/install.sh --repo /path/to/todo_manager
# 同じOS/architectureでビルド済みなら、ビルド不要
integrations/todo/install.sh --repo /path/to/todo_manager --from /path/to/build/todo
python3 integrations/todo/auth.py
lib/link-bin.sh
python3 agents/mcp.py
```

API tokenだけを `~/.config/todo-manager/token` にowner-only（0600）で配置する。
秘密はbootstrap/1Passwordで配布し、公開dotfilesやMCP設定には入れない。
接続先は既定 `https://todo.home.futaba-soft.com`。変更は `TODO_URL`、tokenの別パスは `TODO_TOKEN_FILE`。
MCP起動時にビルド・取得・Google/ChatGPTの認証は行わず、token未設定ならエラーにする。
任意の作業directoryから `todo list` / `todo add TITLE` / `todo mcp` を利用できる。
この導入はremote専用。サーバーの収集処理・SQLite・Souther native libraryはkinjito側にある。
更新も同じinstallerを実行し、旧clientは `~/.local/opt/todo-manager/releases/` に保持する。

Todo用のtoken取得先は `op://Personal/todo-manager-client/credential`。
`integrations/todo/auth.py` は明示実行時だけ1Passwordから読み、XDGのtokenファイルを0600で原子的に置き換える。
`--reference` で別の保護項目を指定できる。取得失敗や不正な値の場合は既存tokenを維持する。
Google/SIWCのrefresh tokenはクライアントへ配らず、kinjitoだけで更新する。
