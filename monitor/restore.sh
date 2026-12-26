#!/bin/bash
# Back to a copy of the database: monitor/restore.sh COPY [yes|anyway], a folder that backup.py made (…/hourly/<time>Z).
# And away from it again:          monitor/restore.sh --back TIME [yes|anyway], the time that a restore named at its end.
# What was deleted for good since then is deleted from it again, before the service starts: the database in use says what that is (backend/migrations/010).
# Nothing that was waiting to be sent in the copy leaves by itself, also with anyway.
# It says how many that are, and stops there while the service runs on; the same command with `yes` goes on. anyway: when the database in use cannot say it any more.
# The copy is read into a database beside the one in use. Only when that worked does the service stop, and both change places. Whatever fails before that leaves everything as it was.
# Nothing is ever written over: what was in use stays as database musagetes_before_<time> and folder before-<time> of the state folder, in both directions.
set -Eeuo pipefail
export PATH=/opt/homebrew/opt/postgresql@17/bin:/usr/local/opt/postgresql@17/bin:/opt/homebrew/bin:$PATH; unset MUSAGETES_STATE MUSAGETES_DATABASE MUSAGETES_CONFIG
S=$HOME/.local/state/musagetes; L=$(cd "$(dirname "$0")/.." && python3 -B -c "import config; print(config.service())"); URL=http://127.0.0.1:${MUSAGETES_PORT:-58470}
G=gui/$(id -u); P=$HOME/Library/LaunchAgents/$L.plist; T=$(date +%Y%m%d_%H%M%S); KEYS="seal.key vapid.pem computer.json"; done_=nothing
on() { psql -h "$S/pg" -v ON_ERROR_STOP=1 -qAtX "$@"; }
start() { launchctl bootstrap "$G" "$P"; for _ in $(seq 60); do curl -sf -o /dev/null -m 5 "$URL/health" && return; sleep .5; done; return 1; }
stopped() {
  [ "$BASH_SUBSHELL" = 0 ] || exit 1                                             # one part of a pipe: the script itself says it, once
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

word=${!#}; case $word in yes|anyway) [ $# -gt 1 ] && set -- "${@:1:$#-1}" || word='' ;; *) word='' ;; esac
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

echo "the steps that are newer than the copy"
D=$(dirname "$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$HOME/.local/bin/musagetes")"); (cd "$D" && .venv/bin/python -c 'import sys, postgres; postgres.load(sys.argv[1])' "host=$S/pg dbname=$new")
again() { # END: deletes in the other database what was deleted in this one, in one transaction, and says how many
  { printf 'begin; create temp table was (j jsonb);\ncopy was from stdin;\n'; on -d musagetes -c 'copy (select musagetes.erased_here()) to stdout' || exit 1; printf '\\.\nselect n::text from (select musagetes.erase_again(j) from was) x (n);\n%s;\n' "$1"; } | on -d "$new"; }
if on -d musagetes -o /dev/null -c 'select musagetes.erased_here()' 2>/dev/null; then
  n=$(again rollback); [ "$n" ]; echo "was deleted since, and will be deleted again: $n"
  [ "$word" = yes ] || { echo "Look at the numbers. To go on: the same command with \`yes\` at its end. Was the deleting itself the mistake? Then first take its rows out of the table erased"; false; }
elif [ "$word" = anyway ]; then echo "WHAT WAS DELETED SINCE CANNOT BE READ in what is in use: it comes back with the copy"
else echo "what was deleted since cannot be read in what is in use, and would come back. To go on: the same command with \`anyway\` at its end"; false; fi
echo "stopping the service"
pid=$(launchctl print "$G/$L" 2>/dev/null | sed -n 's/^[[:space:]]*pid = //p' | head -1 || true); gone() { ! launchctl print "$G/$L" >/dev/null 2>&1 && { [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; }; }          # kill -0 only asks
done_=service; launchctl bootout "$G/$L" 2>/dev/null || true; for _ in $(seq 60); do gone && break; sleep .5; done; gone || { echo "the service does not stop"; false; }
in_use() { on -d postgres -c "select count(*) from pg_stat_activity where datname = 'musagetes' and usename = 'musagetes_app'"; }          # from here to the change of places nobody may write, or it would be missing in both
for _ in $(seq 20); do [ "$(in_use)" != 0 ] || break; sleep .5; done; [ "$(in_use)" = 0 ] || { echo "something is still writing to the database"; false; }
if [ "$word" = anyway ] && ! on -d musagetes -o /dev/null -c 'select musagetes.erased_here()' 2>/dev/null; then on -d "$new" -o /dev/null -c 'select musagetes.erase_again()'
else n=$(again commit); [ "$n" ]; echo "deleted again: $n"; fi                             # nobody deletes anything from here on. All of it, or nothing: then both stay as they are
on -d postgres -1 -o /dev/null -c "select pg_terminate_backend(pid) from pg_stat_activity where datname in ('musagetes', '$new')" -c "alter database musagetes rename to musagetes_before_$T" -c "alter database $new rename to musagetes"
done_=swapped; mkdir -m 700 "$S/before-$T"; for f in files $KEYS; do [ ! -e "$S/$f" ] || mv "$S/$f" "$S/before-$T/"; done
if [ "$back" ]; then for f in files $KEYS; do mv "$C/$f" "$S/"; done; rmdir "$C"
else mv "$S/files.new" "$S/files"; cp -p "$C/seal.key" "$C/vapid.pem" "$S/"; (umask 077; sed -E "s#http://127\.0\.0\.1:[0-9]+#$URL#" "$C/computer.json" >"$S/computer.json"); fi
"$HOME/.local/bin/musagetes" setup                                              # the steps that are newer than the data
start || { echo "the service does not answer"; false; }
echo "DONE: $(curl -s "$URL/health") $(on -d musagetes -c "select (select count(*) from musagetes.todo) || ' to-dos, ' || (select count(*) from musagetes.message where by = 'person') || ' letters, ' || (select count(*) from musagetes.recording) || ' recordings'")"
echo "What was in use before: database musagetes_before_$T, folder $S/before-$T. Back to it: monitor/restore.sh --back $T"
