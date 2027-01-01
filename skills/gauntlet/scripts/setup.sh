#!/bin/sh
set -eu

die() { printf '%s\n' "$*" >&2; exit 1; }

repo=.vendor/gauntlet
templates=$repo/skills/gauntlet/starters
python=.venv/bin/python
case ${1:-} in
    --help|-h) echo 'Usage: sh setup.sh [proof|search|climb|study|brief]  (from the research project root)'; exit 0 ;;
    '') files='' ;;
    proof) files="$templates/check.py $templates/verifier.py" ;;
    search) files="$templates/check.py $templates/verifier.py $templates/search.py" ;;
    climb) files="$templates/climb.py" ;;
    study) files="$templates/plan.py $templates/study.py" ;;
    brief) files="$templates/plan.py $templates/brief.py" ;;
    *) die 'Unknown starter. Run sh setup.sh --help for choices.' ;;
esac
[ "$#" -le 1 ] || die 'Choose one starter at a time.'
for source in $files; do
    file=${source##*/}
    if [ -e "$file" ] || [ -L "$file" ]; then
        die "Refusing to overwrite $file. Omit the starter name to install only."
    fi
done

rev=${GAUNTLET_REV:-}
if [ -f GAUNTLET_REV ]; then
    saved=$(cat GAUNTLET_REV)
    [ -z "$rev" ] || [ "$rev" = "$saved" ] || die 'GAUNTLET_REV conflicts with the project pin. Keep the original pin.'
    rev=$saved
elif [ -z "$rev" ]; then
    [ ! -e "$repo" ] && [ ! -e runs ] || die 'Existing project: set GAUNTLET_REV to its original full commit first.'
    if [ -x "$python" ] && "$python" -I -c 'import importlib.util,sys; sys.exit(importlib.util.find_spec("gauntlet") is None)'; then
        die 'Gauntlet already installed. Set GAUNTLET_REV to the original full commit first.'
    fi
    rev=$(sed -n 's/^<!-- Generated from mallochio\/gauntlet at commit \([0-9a-f]*\)\..*/\1/p' "$(dirname "$0")/../SKILL.md")
fi
case $rev in *[!0-9a-f]*) die 'Use the full lowercase Gauntlet commit in GAUNTLET_REV.' ;; esac
[ "${#rev}" = 64 ] || die 'Set GAUNTLET_REV to the full 64-character Gauntlet commit.'

export GIT_TERMINAL_PROMPT=0
if [ ! -e "$repo" ]; then
    git clone -q --no-checkout https://github.com/mallochio/gauntlet.git "$repo"
    git -C "$repo" checkout -q --detach "$rev"
fi
[ -d "$repo/.git" ] && [ "$(git -C "$repo" rev-parse HEAD)" = "$rev" ] || die "Expected $repo at $rev. Restore that checkout first."
changes=$(git -C "$repo" status --porcelain --untracked-files=normal)
[ -z "$changes" ] || die "Save your changes outside $repo and restore the pinned checkout first."
for source in $files; do
    [ -f "$source" ] || die "This pin lacks ${source##*/}. Omit the starter and use the pinned examples."
done

if [ ! -d .venv ]; then
    if command -v uv >/dev/null; then uv venv --no-project .venv; else python3 -m venv .venv; fi
fi
[ -x "$python" ] && [ -f .venv/pyvenv.cfg ] || die 'Create a working .venv with Python 3.10 through 3.15 first.'
if command -v uv >/dev/null; then
    uv pip install -q --python "$python" --reinstall-package gauntlet-ml "./$repo"
else
    "$python" -m pip install -q --force-reinstall "./$repo"
fi
"$python" -I -c 'import gauntlet'
[ -f GAUNTLET_REV ] || (set -C; printf '%s\n' "$rev" > GAUNTLET_REV)
printf 'Gauntlet %s installed for %s\n' "$rev" "$python"
for source in $files; do
    file=${source##*/}
    (set -C; cat "$source" > "$file")
    printf 'Created %s\n' "$file"
done
