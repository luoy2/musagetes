#!/bin/sh
# Every test, side by side, on databases of their own. Without `quick` also the proof of the schema.
cd "$(dirname "$0")" || exit; git config core.hooksPath hooks 2>/dev/null                    # the hooks see that a new ability is entered first
# One at a time on this computer: the databases of several together use up its shared memory. The next one waits.
[ "${MUSAGETES_ALONE:-}" ] || { MUSAGETES_ALONE=1; export MUSAGETES_ALONE; exec lockf -k "${TMPDIR:-/tmp}/musagetes-check.lock" ./check.sh "$@"; }
python3 capabilities.py || exit
t=$(mktemp -d) || exit; trap 'rm -rf "$t"' EXIT
# what mostly waits, for processes that start and end, runs test by test
alone=$(awk '/^class/ { split($2, a, "[(:]"); c = a[1] } /^    def test_/ { split($2, a, "("); f = FILENAME; sub(/\.py$/, "", f); if (f == "test_client" || c == "Whole") print f "." c "." a[1] }' test_client.py test_flow.py)
# what only this copy has: `private/` is not in the public repository
alone="$alone $([ ! -d private ] || echo private.test_move.Gate)"
chains=$([ "${1:-}" = quick ] || awk '/^class/ { split($2, a, "[(:]"); c = a[1] } /^    def test_/ { split($2, a, "("); print "chromium:test_chains." c "." a[1]; print "webkit:test_chains." c "." a[1] }' test_chains.py)
random=$([ "${1:-}" = quick ] || echo test_random.Said test_random.Done test_random.Sound)
# Twelve at a time: each has a database of its own, and macOS has room for 32 on the whole computer, the one in use among them. The longest begin first.
one='MUSAGETES_CHAINS="$0/went" MUSAGETES_BROWSER="${1%%:*}" .venv/bin/python -m unittest "${1#*:}" >"$0/$1" 2>&1; echo $? >"$0/$1.end"'
printf '%s\n' test_app $chains test_flow.Flow test_hosted test_hear test_flow.Minute test_flow.Words test_flow.Sound test_probe test_clip test_box test_capabilities test_release $random $alone | xargs -P 12 -n 1 sh -c "$one" "$t" &
[ "${1:-}" = quick ] || (MUSAGETES_PYTHON=$PWD/.venv/bin/python backend/proof/run.sh >"$t/proof" 2>&1; echo $? >"$t/proof.end") &
(node check_scenes.js >"$t/scenes" 2>&1; echo $? >"$t/scenes.end") &
(.venv/bin/python backend/proof/without.py places >"$t/without" 2>&1; echo $? >"$t/without.end") &            # each repair is still found where it counts
wait; bad=0
for e in "$t"/*.end; do f=${e%.end}; echo "$(basename "$f"): $(grep -E '^(Ran|OK|FAILED)|checks passed|repairs are' "$f" | tr '\n' ' ')"; [ "$(cat "$e")" = 0 ] || { bad=1; grep '^FAIL' "$f"; grep -v '^ok' "$f" | tail -40; }; done
[ -z "$chains" ] || [ $bad = 1 ] || { python3 capabilities.py ran "$t/went" && python3 compare.py shapes "$t/went"; } || bad=1          # every way in was gone through, and the stand-in of test_app gives nothing that the service does not
exit $bad
