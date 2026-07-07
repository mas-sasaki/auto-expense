{
  description = "auto-expense - 自律型経費精算AIエージェント 開発環境";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs {
          inherit system;
          config.allowUnfree = true; # Terraform や gcloud 等のために必要
        };
        isDarwin = pkgs.stdenv.isDarwin;

      in {

        devShells.default = pkgs.mkShell {
          name = "auto-expense-env";

          buildInputs = with pkgs; [
            # Python
            python312
            uv

            # Node.js (フロントエンド)
            nodejs_22

            # IaC & Cloud
            terraform
            google-cloud-sdk

            # 開発ツール
            go-task
            gh
            pre-commit
            jq

            # コーディングエージェント
            claude-code
            gemini-cli
          ];

          shellHook = ''
            # GCP/BigQueryライブラリ(grpc, pandas等)が動的リンクする Cライブラリを提供
            export LD_LIBRARY_PATH="${pkgs.stdenv.cc.cc.lib}/lib:${pkgs.zlib}/lib:$LD_LIBRARY_PATH"

            # Python & uv の最適化設定
            export PYTHONDONTWRITEBYTECODE=1
            export PYTHONUNBUFFERED=1
            export UV_NO_CACHE=1
            export UV_LINK_MODE=copy
            export TZ="Asia/Tokyo"
            export LANG="en_US.UTF-8"

            # プロジェクトルートの .venv を自動 activate
            if [ -f ".venv/bin/activate" ]; then
              source .venv/bin/activate
            fi

            clear
            echo -e "\033[1;36m🚀 Nix devShell activated: auto-expense\033[0m"

            # flake.lock の更新確認
            CURRENT_REV=$(jq -r '.nodes.nixpkgs.locked.rev' flake.lock 2>/dev/null | head -c 7)
            LATEST_REV=$(nix flake metadata --refresh --json 2>/dev/null | jq -r '.locks.nodes.nixpkgs.locked.rev' 2>/dev/null | head -c 7)

            if [ -n "$CURRENT_REV" ] && [ -n "$LATEST_REV" ] && [ "$CURRENT_REV" != "$LATEST_REV" ]; then
              echo -e "\033[1;33m⚠️  Nix flake update available: $CURRENT_REV -> $LATEST_REV\033[0m"
              echo -e "\033[33m   Run 'nix flake update' to update.\033[0m"
            else
              echo -e "\033[1;32m✓ All packages are up to date.\033[0m"
            fi
          '';
        };
      }
    );
}