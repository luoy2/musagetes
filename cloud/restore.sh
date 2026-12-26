#!/bin/sh
# Back to a nightly dump, as the role musagetes-restore. Nothing of anybody comes to this computer:
#   cloud/restore.sh list                  the dumps, and whether the service may log in
#   cloud/restore.sh try [TIME]            a rehearsal. The service runs on
#   cloud/restore.sh now TIME [anyway]     to that dump. The service stands still meanwhile, some minutes. `anyway`: also when files are lost, or nobody is in it
#   cloud/restore.sh start [anyway]        goes on after a `now` that was cut off, and starts the service. One that runs is stopped first
set -eu
usage() { sed -n '2,6s/^# \{0,1\}//p' "$0"; exit 2; }
case "${1:-} $#" in
  "list 1"|"try 1"|"try 2"|"now 2"|"start 1") ;;
  "now 3") [ "$3" = anyway ] || usage;;
  "start 2") [ "$2" = anyway ] || usage;;
  *) usage;;
esac
export AWS_REGION=us-east-1 AWS_PAGER=""
say() { echo "restore: $*"; }
no() { echo "restore: $*" >&2; exit 1; }
number() { aws ecs update-service --cluster musagetes --service musagetes --desired-count "$1" >/dev/null; }
umask 077; t=$(mktemp -d); state=none
# none: we did not stop the service, so we do not start it. unsure: we stopped it. sure: the task said that the service may run
end() {
  code=$?; trap - EXIT INT TERM; rm -rf "$t"
  case $state in
    sure) say "the service starts"; { number 1 && aws ecs wait services-stable --cluster musagetes --services musagetes && say "the service runs"; } || { echo "restore: THE SERVICE DOES NOT RUN. Look at its log, then: cloud/restore.sh start" >&2; code=1; };;
    unsure) echo "restore: THE SERVICE STANDS STILL, because the task did not say that all is well. $task Then: cloud/restore.sh start" >&2; code=1;;
  esac
  exit "$code"
}
trap end EXIT; trap 'exit 130' INT TERM; task=

others() {                                                                      # restores that have not ended, but for $1, which has to be among them. One that is stopping is listed as STOPPED and can still write
  for s in RUNNING STOPPED; do aws ecs list-tasks --cluster musagetes --family musagetes-restore --desired-status $s --query taskArns >"$t/$s" || return 1; done
  ids=$(jq -rs '[.[] | .[]?] | unique[]' "$t/RUNNING" "$t/STOPPED")
  if [ -n "$1" ]; then echo "$ids" | grep -qxF "$1" || return 1; fi             # ECS lists a new one only after a moment, and so perhaps the other one too
  [ -n "$ids" ] || return 0
  # shellcheck disable=SC2086
  aws ecs describe-tasks --cluster musagetes --tasks $ids >"$t/tasks" || return 1
  # one of which it says nothing has not ended as far as we know
  jq -r --arg me "$1" --arg ids "$ids" '[.tasks[]? | select(.lastStatus)] as $t | if (.failures // []) == [] and ($ids | split("\n")) - [$t[].taskArn] == [] then [$t[] | select(.lastStatus != "STOPPED" and .taskArn != $me) | .taskArn] | join(" ") else error("unknown") end' "$t/tasks" 2>/dev/null || return 1
}
surely() { n=0; until others "$1"; do n=$((n + 1)); [ $n -lt 15 ] || return 1; sleep 2; done; }
wait_for() { echo "another restore has not ended: $1. Wait for it: aws ecs wait tasks-stopped --cluster musagetes --tasks $1"; }

aws ecs describe-services --cluster musagetes --services musagetes --query 'services[0]' >"$t/service"; jq -e .networkConfiguration "$t/service" >"$t/network" || no "no service: cloud/stack.sh"
runs=$(jq -r .desiredCount "$t/service"); case $runs in 0|1) ;; *) no "the service does not say how many run: $runs";; esac
image=$(aws ecs describe-task-definition --task-definition "$(jq -r .taskDefinition "$t/service")" --query 'taskDefinition.containerDefinitions[0].image' --output text)          # what runs knows the tables it needs
aws ecs describe-task-definition --task-definition musagetes-restore --query taskDefinition >"$t/old"
if [ "$(jq -r '.containerDefinitions[0].image' "$t/old")" = "$image" ]; then def=$(jq -r .taskDefinitionArn "$t/old"); else
  jq --arg i "$image" '.containerDefinitions[0].image = $i | del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities, .registeredAt, .registeredBy, .deregisteredAt)' "$t/old" >"$t/new"
  def=$(aws ecs register-task-definition --cli-input-json "file://$t/new" --query taskDefinition.taskDefinitionArn --output text)
fi
what=$1
jq -n '{containerOverrides: [{name: "restore", command: $ARGS.positional}]}' --args "$@" >"$t/what"

case $what in now|start) them=$(surely "") || no "ECS does not say whether another restore runs"; [ -z "$them" ] || no "$(wait_for "$them")";; esac
case "$what $runs" in "now 1"|"start 1") say "the service stops"; state=unsure; number 0; aws ecs wait services-stable --cluster musagetes --services musagetes;; esac
said=$(aws ecs run-task --cluster musagetes --launch-type FARGATE --task-definition "$def" --network-configuration "file://$t/network" --overrides "file://$t/what" --tags key=project,value=musagetes key=Name,value=musagetes-restore --query '[tasks[0].taskArn, failures[0].reason]' --output text)
case $said in arn:*) task="The task: ${said%%[[:space:]]*}.";; *) no "it did not start: $said";; esac; id=${said%%[[:space:]]*}
case $what in now|start)                                                        # two that began at the same moment mostly see each other here. If not, the lock in the database lets one of them work
  them=$(surely "$id") || them="(ECS does not say which)"
  [ -z "$them" ] || { aws ecs stop-task --cluster musagetes --task "$id" >/dev/null || echo "restore: this one could not be stopped: $id" >&2; no "$(wait_for "$them")"; };;
esac
n=0; until aws ecs wait tasks-stopped --cluster musagetes --tasks "$id"; do n=$((n + 1)); [ $n -lt 6 ] || no "no end after an hour: $id"; done
aws logs get-log-events --log-group-name /musagetes --log-stream-name "restore/restore/${id##*/}" --start-from-head --query 'events[].[message]' --output text || :
end=$(aws ecs describe-tasks --cluster musagetes --tasks "$id" --query 'tasks[0].[containers[0].exitCode, stoppedReason, containers[0].reason]' --output text)
code=${end%%[[:space:]]*}
case "$state $code" in "unsure 0"|"unsure 4") state=sure;; esac                  # restore.py says what its numbers mean
[ "$code" = 0 ] || no "it failed: $end"
case "$what $runs" in "start 0") state=sure;; "now 0") say "done. The service stood still before and still does: cloud/restore.sh start";; esac
