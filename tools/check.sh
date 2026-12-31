#!/bin/sh
# Every test, side by side, on databases of their own. Without `quick` also the proof of the schema.
cd "$(dirname "$0")/.." || exit; git config core.hooksPath hooks 2>/dev/null                    # the hooks see that a new ability is entered first
# One at a time on this computer: the databases of several together use up its shared memory. The next one waits.
[ "${MUSAGETES_ALONE:-}" ] || { MUSAGETES_ALONE=1; export MUSAGETES_ALONE; exec lockf -k "${TMPDIR:-/tmp}/musagetes-check.lock" tools/check.sh "$@"; }
python3 server/capabilities.py || exit
python3 tools/places.py || exit                                                            # every file lies where AGENTS.md says
python3 clients/build.py check || exit                                                       # what is put together of the parts of the clients
python3 tools/copies.py || exit                                                            # a skill that has its original elsewhere is not changed here
python3 test/throwaway.py                                                                         # databases of tests that were killed
t=$(mktemp -d) || exit; trap 'rm -rf "$t"' EXIT
# what mostly waits, for processes that start and end, runs test by test
alone=$(awk '/^class/ { split($2, a, "[(:]"); c = a[1] } /^    def test_/ { split($2, a, "("); f = FILENAME; gsub(/.*\/|\.py$/, "", f); if (f == "test_client" || c == "Whole") print f "." c "." a[1] }' test/test_client.py test/test_flow.py)
# what only this copy has: `private/`, `hosted/` and `cloud/` are not in the public repository
ours=$(for t in test_cloud test_machine test_restore; do [ ! -f test/$t.py ] || echo $t; done)
layer=$(ls hosted/test_*.py 2>/dev/null); pay=${layer:+test_account test_pay new:test_pay}
alone="$alone $(cat private/tests 2>/dev/null)"
chains=$([ "${1:-}" = quick ] || awk '/^class/ { split($2, a, "[(:]"); c = a[1] } /^    def test_/ { split($2, a, "("); f = FILENAME; gsub(/.*\/|\.py$/, "", f); print "chromium:" f "." c "." a[1]; print "webkit:" f "." c "." a[1] }' test/test_chains.py ${layer:+hosted/test_pays.py})
random=$([ "${1:-}" = quick ] || echo test_random.Said test_random.Done test_random.Sound)
# the real Claude Code and Codex, each from nothing to its first answer; they mostly wait
agents=$([ "${1:-}" = quick ] || awk '/^class [A-Z][a-z]*\(Bench\)/ { split($2, a, "[(:]"); c = a[1]; if (c != "Sessions") print "test_agents." c } /^    def test_/ && c == "Sessions" { split($2, a, "("); print "test_agents.Sessions." a[1] }' test/test_agents.py)
# the real GitHub Copilot, which is not on every computer: only where MUSAGETES_COPILOT names the program. The last line says it where it does not
copilot=$([ "${1:-}" = quick ] || [ -z "${MUSAGETES_COPILOT:-}" ] || echo test_copilot.Real)
all="test_app $chains test_flow.Flow test_hosted $pay test_hear test_flow.Minute test_flow.Leaves test_flow.Words test_flow.Sound test_flow.Before test_flow.Feedback test_wipe test_probe test_clip test_box $ours test_review test_now test_start test_capabilities test_places test_copies test_release test_throwaway test_words test_copilot.Wait test_copilot.Connect $random $agents $copilot $alone"
# Every test there is, is named in it: a file by itself, or each of its classes. `quick` leaves out the chains through both engines, what is made up at random and the real clients.
missed=$(printf '%s\n' $all | sed 's/^[a-z]*://' | awk -v quick="${1:-}" 'NR == FNR { split($0, p, "."); had[p[1]] = 1; had[p[1] "." p[2]] = 1; next }
  FNR == 1 { f = FILENAME; gsub(/.*\/|\.py$/, "", f); c = ""; out = quick == "quick" && f ~ /^test_(chains|pays|random|agents)$/; if (!out && !(f in had)) print f } /^class/ { split($2, a, "[(:]"); c = a[1] }
  /^    def test_/ && !out && f in had && !((f ".") in had) && !((f "." c) in had) && f "." c != "test_copilot.Real" { print f "." c; had[f "." c] = 1 }' - test/test_*.py $layer)
[ -z "$missed" ] || { echo "check.sh does not run these tests. Name them in its list:"; echo "$missed"; exit 1; }
# Twelve at a time: each has a database of its own, and macOS has room for 32 on the whole computer, the one in use among them. The longest begin first.
one='MUSAGETES_CHAINS="$0/went" MUSAGETES_BROWSER="${1%%:*}" MUSAGETES_BOOKS="${1%%:*}" PYTHONPATH=test:hosted .venv/bin/python -m unittest "${1#*:}" >"$0/$1" 2>&1; echo $? >"$0/$1.end"'
printf '%s\n' $all | xargs -P 12 -n 1 sh -c "$one" "$t" &
[ "${1:-}" = quick ] || (MUSAGETES_PYTHON=$PWD/.venv/bin/python database/proof/run.sh >"$t/proof" 2>&1; echo $? >"$t/proof.end") &
# the watch over the service, which has a folder and a path of its own and is not in the public repository: every file there is by its name
for m in monitor/test_*.py; do [ ! -f "$m" ] || (m=$(basename "$m" .py); cd monitor && ../.venv/bin/python -W ignore -m unittest "$m" >"$t/monitor.$m" 2>&1; echo $? >"$t/monitor.$m.end") & done
(node test/check_scenes.js >"$t/scenes" 2>&1; echo $? >"$t/scenes.end") &
(node test/check_posthog.mjs >"$t/posthog" 2>&1; echo $? >"$t/posthog.end") &                                          # what a page tells PostHog, without a network
(node test/check_holding.mjs >"$t/holding" 2>&1; echo $? >"$t/holding.end") &                                          # a recording in hand and those that were stopped, in random order
(.venv/bin/python database/proof/without.py places >"$t/without" 2>&1; echo $? >"$t/without.end") &            # each repair is still found where it counts
wait; bad=0
for e in "$t"/*.end; do f=${e%.end}; echo "$(basename "$f"): $(grep -E '^(Ran|OK|FAILED)|checks passed|repairs are' "$f" | tr '\n' ' ')"; [ "$(cat "$e")" = 0 ] || { bad=1; grep -E '^(FAIL|ERROR)' "$f"; awk '/^(FAIL|ERROR): / { if (n++) exit } /^=====/ && n { exit } n' "$f"; echo "… the end of $(basename "$f"):"; grep -v '^ok' "$f" | tail -40; }; done
[ -z "$chains" ] || [ $bad = 1 ] || { python3 server/capabilities.py ran "$t/went" && python3 tools/compare.py shapes "$t/went"; } || bad=1          # every way in was gone through, and the stand-in of test_app gives nothing that the service does not
[ "${1:-}" = quick ] || [ -n "$copilot" ] || echo "not run: test_copilot.Real, the real GitHub Copilot"
exit $bad
