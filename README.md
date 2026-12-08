# shared-ci

複数の個人プロジェクトで使う静的チェックとGUI起動確認の実行コードを、1つのリポジトリで管理します。既存のリポジトリ別Actionsは置き換えません。

## 現在のチェック

- 言語共通の差分: `node checks/diff-check.mjs /path/to/project BASE_SHA HEAD_SHA`。マージベースからPR先端までのテキスト差分で、新しく入った末尾空白や競合マーカーなどを検出します。対象コミットとマージベースを含むGit履歴が必要です。
- JS/TSの書式: `npm run format:check -- '/path/to/project/**/*.{js,jsx,ts,tsx,mjs,cjs,mts,cts}'`。対象に変更を書き込みません。
- Pythonの静的チェック: `ruff check --config config/ruff.toml /path/to/project`。未使用のimportや未定義の名前などを確認します。書式は `ruff format --check --config config/ruff.toml /path/to/project` で別に確認できます。
- Web GUI: PR版を隔離したテスト環境で起動してから `node checks/web-smoke.mjs http://127.0.0.1:4173/`。Chromiumでページを読み込み、HTTP成功と画面に出るテキストを確認します。ローカルの同一オリジンだけを使うテスト用で、特定アプリのボタン操作や見た目の比較、外部サービス連携はしません。
- Windows GUI: 操作可能なデスクトップを持つ隔離Windows環境で、ビルド済みのEXEを `pwsh -File checks/windows-smoke.ps1 -Executable 'C:\path\to\app.exe'` で起動します。起動元または実行中の子プロセスの可視ウィンドウを確認し、終了時に起動したプロセスを後始末します。正常終了・操作・保存・描画内容を検証するテストではありません。

## このリポジトリの自己テスト

```sh
npm ci --ignore-scripts
npx --no-install playwright install chromium --only-shell
npm run format:check -- .
npm test
```

GitHub Actionsの `Shared CI self-test` はこのリポジトリの自己テストだけを実行します。別リポジトリのPRを受け取るものではありません。

Windowsデスクトップでの自己テスト: `pwsh -File tests/windows-smoke.test.ps1`。付属のWinFormsサンプルで、通常起動、子プロセス所有のウィンドウ、早期終了、ウィンドウなしのタイムアウトを確認します。サンプルのビルド用に.NET FrameworkのC#コンパイラが必要です。

## 別リポジトリとの接続（未設定）

最初はテスト用リポジトリ1つで、PRの対象コミットにチェック結果を返すところまで試します。まず結果表示のみとし、マージ必須化は別に検証します。PRコードの実行環境にはGitHub Appの秘密鍵や結果投稿用の資格情報を渡しません。ブラウザのリクエストフィルタはネットワーク隔離ではないため、信頼できないPRを実行する前にランナー側で通信を制限します。対応外や設定不足は、実行済みの成功と区別します。
