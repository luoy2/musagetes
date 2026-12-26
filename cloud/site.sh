#!/bin/sh
# Brings the home page and its /privacy to where everybody sees them: cloud/site.sh COMMIT, as the role musagetes-release. `cloud/site.sh COMMIT FOLDER` only writes them there, to be read first.
# release.sh does not do this: what is said to the public changes only when somebody means it to. VERCEL_SITE and VERCEL_SCOPE say where it lies: a project of its own. VERCEL_PROJECT is the one of the app, and refused. Both are ids, prj_…. VERCEL_SITE_TOKEN is for that project alone.
set -eu
[ $# = 1 ] || [ $# = 2 ] || { sed -n '2,3s/^# //p' "$0"; exit 2; }
to=${2:-}; case $to in ''|/*) ;; *) to=$PWD/$to;; esac
cd "$(dirname "$0")/.."; export AWS_REGION=us-east-1 AWS_PAGER=""; [ $# = 2 ] || : "${VERCEL_SITE:?} ${VERCEL_PROJECT:?} ${VERCEL_SCOPE:?} ${VERCEL_SITE_TOKEN:?}"
no() { echo "site: $*" >&2; exit 1; }
[ -z "$to" ] || [ ! -e "$to" ] || no "$to is there already"
[ $# = 2 ] || case $VERCEL_SITE:$VERCEL_PROJECT in "$VERCEL_PROJECT:$VERCEL_SITE") no "VERCEL_SITE is the project of the app";; prj_*:prj_*) ;; *) no "VERCEL_SITE and VERCEL_PROJECT are ids of projects, prj_…";; esac
umask 077; t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
commit=$(git rev-parse --verify "$1^{commit}")
aws ssm get-parameters --names /musagetes/settings --query 'Parameters[0].Value' --output text >"$t/settings"; jq -e .site "$t/settings" >/dev/null || no "the settings name no site: cloud/secrets.sh settings"
mkdir "$t/src"; git archive -o "$t/src.tar" "$commit"; tar -x -C "$t/src" -f "$t/src.tar"
MUSAGETES_SETTINGS=$(cat "$t/settings") .venv/bin/python "$t/src/client.py" site "$t/out"
if [ $# = 2 ]; then mv "$t/out" "$to"; echo "site: $commit lies in $to, and nowhere else"; exit; fi
VERCEL_TOKEN=$VERCEL_SITE_TOKEN vercel deploy "$t/out" --prod --yes --global-config "$t/vercel" --project "$VERCEL_SITE" --scope "$VERCEL_SCOPE"
echo "site: $commit is live"
