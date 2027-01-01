# Run the repository checks on the local Python version.
check: lint test

lint:
    uv run --locked ruff check src
    uv run --locked ruff format --check src
    uv run --locked pyright
    uvx --python 3.12 pre-commit@4.7.0 run --hook-stage manual --all-files
    uvx --from 'git+https://github.com/mallochio/lint-policy@v0.4.4' lintpolicy-baseline --check

test:
    uv run --locked pytest -n auto -m 'not llm_live and not extra' -rs

# Prepare the locked environment and existing commit hooks once per clone.
setup:
    uv sync --locked
    uv python install 3.11 3.12
    command -v pre-commit >/dev/null || uv tool install --python 3.12 pre-commit==4.7.0
    pre-commit install --install-hooks
    hook=$(git rev-parse --git-path hooks/pre-push); test "$hook" -ef .githooks/pre-push || ln -s "$PWD/.githooks/pre-push" "$hook"
