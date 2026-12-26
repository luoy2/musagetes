#!/bin/sh
# Puts what the container needs into SSM, always from stdin, as the role musagetes-setup:
#   cloud/secrets.sh database POOLER PROJECT    the administrator's password; makes every other password and both keys, once
#   cloud/secrets.sh speech-key                 also a new one
#   cloud/secrets.sh sign-in-secret             also a new one
#   cloud/secrets.sh settings                   settings.example.json, filled in; also a changed one
# A running container keeps what it started with: a change counts from the next release.sh on.
set -eu
export AWS_REGION=us-east-1 AWS_PAGER=""
no() { echo "secrets: $*" >&2; exit 1; }
# NAME TYPE OVERWRITE, the value from stdin: the list of processes shows none
put() { jq -Rs --arg n "/musagetes/$1" --arg t "$2" --argjson o "$3" '{Name: $n, Type: $t, Overwrite: $o, Value: rtrimstr("\n")} | if .Value == "" then error("nothing came") else . end' >"$t/put"; aws ssm put-parameter --cli-input-json "file://$t/put" >/dev/null; echo "secrets: /musagetes/$1"; }
umask 077; t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
case "${1:-} $#" in
  "speech-key 1"|"sign-in-secret 1") put "$1" SecureString true;;
  "settings 1")
    cat >"$t/settings"; jq -e 'type == "object"' "$t/settings" >/dev/null || no "this is no JSON"
    ! grep -q '<' "$t/settings" || no "something in <> is not filled in"
    jq -c . "$t/settings" | put settings String true;;
  "database 3")
    pooler=$2 project=$3; IFS= read -r admin || [ "$admin" ] || no "the administrator's password comes on stdin"
    # A second key would sign everybody out, a second password would shut the service out
    there=$(aws ssm get-parameters --names /musagetes/database /musagetes/setup/database /musagetes/backup-password /musagetes/seal-key /musagetes/push-key --query 'Parameters[].Name' --output text)
    [ -z "$there" ] || no "there already: $there. Only if the service never ran: aws ssm delete-parameters --names, with these, and once more"
    app=$(openssl rand -hex 24)
    dsn() { printf 'host=%s port=%s dbname=postgres user=musagetes_app.%s password=%s sslmode=require' "$pooler" "$1" "$project" "$app"; }
    printf %s "$admin" | put setup/admin-password SecureString true
    printf %s "postgres.$project" | put setup/admin String true
    openssl rand -hex 24 | put backup-password SecureString false
    openssl rand -base64 32 | put seal-key SecureString false
    openssl rand -base64 32 | put push-key SecureString false
    dsn 5432 | put setup/database SecureString false                # `setup` needs a whole session
    dsn 6543 | put database SecureString false;;                    # the service: one transaction at a time
  *) sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 2;;
esac
