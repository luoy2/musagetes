#!/bin/bash
# Back to a copy of the database: monitor/restore.sh COPY, a folder that backup.py made (…/hourly/<time>Z).
# And away from it again:          monitor/restore.sh --back TIME, the time that a restore named at its end.
# The copy is read into a database beside the one in use. Only when that worked does the service stop, and both change places. Whatever fails before that leaves everything as it was.
# Nothing is ever written over: what was in use stays as database musagetes_before_<time> and folder before-<time> of the state folder, in both directions.
set -Eeuo pipefail
export PATH=/opt/homebrew/opt/postgresql@17/bin:/usr/local/opt/postgresql@17/bin:/opt/homebrew/bin:$PATH; unset MUSAGETES_STATE MUSAGETES_DATABASE MUSAGETES_CONFIG
S=$HOME/.local/state/musagetes; L=$(cd "$(dirname "$0")/.." && python3 -B -c "import config; print(config.service())"); URL=http://127.0.0.1:${MUSAGETES_PORT:-58470}
G=gui/$(id -u); P=$HOME/Library/LaunchAgents/$L.plist; T=$(date +%Y%m%d_%H%M%S); KEYS="seal.key vapid.pem computer.json"; done_=nothing
on() { psql -h "$S/pg" -v ON_ERROR_STOP=1 -qAtX "$@"; }
start() { launchctl bootstrap "$G" "$P"; for _ in $(seq 60); do curl -sf -o /dev/null -m 5 "$URL/health" && return; sleep .5; done; return 1; }
stopped() {
  echo "STOPPED at line $1."
  case $done_ in
    nothing) echo "Nothing was changed, and the service was not touched." ;;
    service) echo "The data is as it was. The service is started again."; start || echo "It does not answer: look at $S/serve.log" ;;
    swapped) echo "The databases have changed places, but this did not end: look at $S/serve.log. What was in use: database musagetes_before_$T, folder $S/before-$T. Back to it: monitor/restore.sh --back $T" ;;
  esac; exit 1; }
trap 'stopped $LINENO' ERR
has() { local f; for f in files $KEYS; do [ -e "$1/$f" ] || { echo "$1 has no $f"; return 1; }; done; }
whole() { # DATABASE FOLDER: every file that the database names is in the folder
  local k names lost=0; names=$(on -d "$1" -c 'select key from musagetes.file'); while read -r k; do [ -z "$k" ] || [ -f "$2/$k" ] || lost=$((lost + 1)); done <<<"$names"; [ $lost = 0 ] || { echo "$lost files are missing in $2"; return 1; }; }

case ${1:-} in
  --back) back=${2:-}; [[ $back =~ ^[0-9]{8}_[0-9]{6}$ ]] || { echo "usage: monitor/restore.sh --back TIME. There are:"; ls "$S" | sed -n 's/^before-/  /p'; false; }; new=musagetes_before_$back C=$S/before-$back; has "$C" ;;
  ''|-*) echo "usage: monitor/restore.sh COPY | --back TIME"; false ;;
  *) back='' new=musagetes_new C=${1%/}; [ -e "$C/musagetes.dump" ] || { echo "$C has no musagetes.dump"; false; }; has "$C" ;;
esac
[ -f "$P" ] || { echo "no $P: install the service first"; false; }
at=$(launchctl print "$G/$L" 2>/dev/null | sed -n 's/^[[:space:]]*path = //p' | head -1 || true); [ -z "$at" ] || [ "$at" = "$P" ] || { echo "$L runs from $at, not from this home"; false; }
on -d postgres -c 'select 1' >/dev/null || { echo "no Postgres in $S/pg: run \`musagetes setup\` first, also because the copy holds no logins"; false; }

if [ "$back" ]; then
  [ "$(on -d postgres -c "select count(*) from pg_database where datname = '$new'")" = 1 ] || { echo "no database $new"; false; }
  whole "$new" "$C/files"
else
  echo "reading $(basename "$C") into a database beside the one in use"
  on -d postgres -c 'drop database if exists musagetes_new' -c 'create database musagetes_new' 2>/dev/null
  pg_restore --exit-on-error -h "$S/pg" -d musagetes_new "$C/musagetes.dump"
  rm -rf "$S/files.new"; cp -Rcp "$C/files" "$S/files.new"; whole musagetes_new "$S/files.new"
fi

echo "stopping the service"
done_=service; launchctl bootout "$G/$L" 2>/dev/null || true; for _ in $(seq 60); do launchctl print "$G/$L" >/dev/null 2>&1 || break; sleep .5; done
on -d postgres -1 -o /dev/null -c "select pg_terminate_backend(pid) from pg_stat_activity where datname in ('musagetes', '$new')" -c "alter database musagetes rename to musagetes_before_$T" -c "alter database $new rename to musagetes"
done_=swapped; mkdir -m 700 "$S/before-$T"; for f in files $KEYS; do [ ! -e "$S/$f" ] || mv "$S/$f" "$S/before-$T/"; done
if [ "$back" ]; then for f in files $KEYS; do mv "$C/$f" "$S/"; done; rmdir "$C"
else mv "$S/files.new" "$S/files"; cp -p "$C/seal.key" "$C/vapid.pem" "$S/"; (umask 077; sed -E "s#http://127\.0\.0\.1:[0-9]+#$URL#" "$C/computer.json" >"$S/computer.json"); fi
"$HOME/.local/bin/musagetes" setup                                              # the steps that are newer than the data
start || { echo "the service does not answer"; false; }
echo "DONE: $(curl -s "$URL/health") $(on -d musagetes -c "select (select count(*) from musagetes.todo) || ' to-dos, ' || (select count(*) from musagetes.message where by = 'person') || ' letters, ' || (select count(*) from musagetes.recording) || ' recordings'")"
echo "What was in use before: database musagetes_before_$T, folder $S/before-$T. Back to it: monitor/restore.sh --back $T"
