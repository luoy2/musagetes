#!/bin/bash
# Everything against a throwaway Postgres 17 on a unix socket: data, socket and copies lie in one temporary folder that is removed at the end.
# The parts run side by side, each in databases of its own made from the loaded schema. usage: run.sh [part ...]
# Needs Postgres 17, node and a Python 3.12 with `cryptography` (MUSAGETES_PYTHON). STORM=60 lets the storm run for a minute.
set -u
HERE=$(cd "$(dirname "$0")" && pwd); TMP=$(mktemp -d /tmp/mgf.XXXXXX) || exit; export PGHOST=$TMP TMP PYTHONDONTWRITEBYTECODE=1
stop() { pg_ctl -D "$TMP/pg" -m immediate -w stop >/dev/null 2>&1; rm -rf "$TMP"; }
trap stop EXIT; trap 'exit 130' INT TERM
export PATH=/opt/homebrew/opt/postgresql@17/bin:/opt/homebrew/bin:$PATH
PY=${MUSAGETES_PYTHON:-$HERE/../../.venv/bin/python}
HOSTED=$HERE/../../hosted                                                        # what lies upon this: its steps among the others, and its part. Not in the public repository
MOVE=$HERE/../../private/move                                                    # the move from the program before the database; not in the public repository
PARTS=${*:-letters mesh sound people storm $([ ! -d "$HOSTED" ] || echo pays) $([ ! -d "$MOVE" ] || echo switch evening words real)}
[ -d "$HOME/.local/state/musagetes" ] || PARTS=${PARTS/real/}
all() {
  postgres --version
  [ -d "$HERE/node_modules/pg" ] || (cd "$HERE" && npm ci --silent --prefer-offline) || return 1
  initdb -D "$TMP/pg" -U super --auth=trust -E UTF8 --locale=C >/dev/null && pg_ctl -D "$TMP/pg" -w -l "$TMP/log" -o "-c listen_addresses='' -k $TMP -c max_connections=150 -c deadlock_timeout=200ms" start >/dev/null || return 1
  # like Supabase's "postgres" role: may create roles and pass row security, is no superuser
  psql -qX -v ON_ERROR_STOP=1 -U super postgres -c "create role host login createdb createrole bypassrls" -c "create database empty owner host" && psql -qX -v ON_ERROR_STOP=1 -U host empty -f "${SCHEMA:-$HERE/../schema.sql}" || return 1
  "$PY" -I -c 'import sys, pathlib; print(*sorted((f for d in sys.argv[1:] for f in pathlib.Path(d).glob("[0-9]*.sql")), key=lambda f: f.stem), sep="\n")' ${MIGRATIONS:-"$HERE/../migrations" "$HOSTED/steps"} >"$TMP/steps" && [ -s "$TMP/steps" ] || return 1          # the order of server/postgres.py
  while IFS= read -r f; do psql -qX1 -v ON_ERROR_STOP=1 -U host empty -c "set search_path = musagetes, pg_temp" -f "$f" </dev/null || return 1; done <"$TMP/steps"
  echo "schema.sql loaded by a role without superuser: $(psql -qAtX -U host empty -c "select count(*) from pg_tables where schemaname = 'musagetes'") tables, $(psql -qAtX -U host empty -c "select count(*) from pg_proc where pronamespace = 'musagetes'::regnamespace") functions"
  psql -qX -v ON_ERROR_STOP=1 -U host empty -f "$HERE/replay.sql" || return 1
  local bad=0 p r i=0 pid=()
  for p in $PARTS; do createdb -U host -T empty "$p" || return 1; case $p in evening|words|real) createdb -U host -T empty "${p}2" || return 1; esac; done
  for p in $PARTS; do
    case $p in evening|words|real) DB=$p "$PY" -I -B "$MOVE/check_move.py" "$p" ;; switch) "$PY" -I -B "$MOVE/check_switch.py" ;; pays) DB=$p node "$HOSTED/proof/pays.mjs" ;; *) DB=$p node "$HERE/$p.mjs" ;; esac >"$TMP/$p.out" 2>&1 & pid+=($!)
  done
  for p in $PARTS; do wait "${pid[$i]}"; r=$?; i=$((i + 1)); echo; echo "===== $p"; cat "$TMP/$p.out"; [ $r = 0 ] || { bad=$((bad + 1)); echo "PART FAILED: $p (exit $r)"; }; done
  grep -h -A5 "deadlock detected" "$TMP/log" && bad=$((bad + 1))
  echo; echo "$(cat "$TMP"/*.out | grep -c '^ok ') checks passed, $(cat "$TMP"/*.out | grep -c '^FAIL') failed, $bad parts failed, $SECONDS s"; return $bad
}
all 2>&1 | tee "${OUT:-$HERE/output.txt}"; exit "${PIPESTATUS[0]}"
