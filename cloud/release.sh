#!/bin/sh
# Brings a commit live whose image is in the registry: cloud/release.sh [COMMIT], as the role musagetes-release.
# First the tables, then the pages, then the service. It stops at the first failure; what ran before goes on running. VERCEL_PROJECT (prj_…) and VERCEL_SCOPE say where the pages lie, VERCEL_TOKEN is for that project alone: whoever else is signed in at Vercel on this computer is never asked.
set -eu
[ $# -le 1 ] || { sed -n '2,3s/^# //p' "$0"; exit 2; }
cd "$(dirname "$0")/.."; export AWS_REGION=us-east-1 AWS_PAGER=""; : "${VERCEL_PROJECT:?} ${VERCEL_SCOPE:?} ${VERCEL_TOKEN:?}"
say() { echo "release: $*"; }
no() { echo "release: $*" >&2; exit 1; }
case $VERCEL_PROJECT in prj_*) ;; *) no "VERCEL_PROJECT is not the id of a project, prj_…";; esac
umask 077; t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
commit=$(git rev-parse --verify "${1:-HEAD}^{commit}")
aws ecr describe-images --repository-name musagetes --image-ids "imageTag=$commit" >/dev/null || no "no image of $commit: cloud/image.sh"
aws ecs describe-services --cluster musagetes --services musagetes --query 'services[0]' >"$t/service"; jq -e .networkConfiguration "$t/service" >"$t/network" || no "no service: cloud/stack.sh"
aws ssm get-parameters --names /musagetes/settings --query 'Parameters[0].Value' --output text >"$t/settings"; jq -e .address "$t/settings" >/dev/null || no "no settings: cloud/secrets.sh settings"

# FAMILY: the newest definition once more, with the image of this commit. None is changed.
define() {
  aws ecs describe-task-definition --task-definition "$1" --query taskDefinition >"$t/old" &&
  jq --arg c "$commit" '.containerDefinitions[0].image |= sub(":[^:/]*$"; ":" + $c) | del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities, .registeredAt, .registeredBy, .deregisteredAt)' "$t/old" >"$t/new" &&
  aws ecs register-task-definition --cli-input-json "file://$t/new" --query taskDefinition.taskDefinitionArn --output text
}

say "the tables"
def=$(define musagetes-setup)
task=$(aws ecs run-task --cluster musagetes --launch-type FARGATE --task-definition "$def" --network-configuration "file://$t/network" --query '[tasks[0].taskArn, failures[0].reason]' --output text)
case $task in arn:*) task=${task%%[[:space:]]*};; *) no "setup did not start: $task";; esac
aws ecs wait tasks-stopped --cluster musagetes --tasks "$task"
end=$(aws ecs describe-tasks --cluster musagetes --tasks "$task" --query 'tasks[0].[containers[0].exitCode, stoppedReason, containers[0].reason]' --output text)
aws logs get-log-events --log-group-name /musagetes --log-stream-name "setup/setup/${task##*/}" --query 'events[].[message]' --output text || :          # none, if it did not come so far
case $end in 0[[:space:]]*) ;; *) no "setup: $end";; esac

say "the pages"
mkdir "$t/src"; git archive -o "$t/src.tar" "$commit"; tar -x -C "$t/src" -f "$t/src.tar"
MUSAGETES_SETTINGS=$(cat "$t/settings") .venv/bin/python "$t/src/client.py" front "$t/out"
vercel deploy "$t/out" --prod --yes --global-config "$t/vercel" --project "$VERCEL_PROJECT" --scope "$VERCEL_SCOPE"

say "the service"
def=$(define musagetes)
aws ecs update-service --cluster musagetes --service musagetes --task-definition "$def" --desired-count 1 >/dev/null
aws ecs wait services-stable --cluster musagetes --services musagetes || no "the service is not steady after ten minutes"
# steady it is too when ECS gave up and went back by itself
runs=$(aws ecs describe-services --cluster musagetes --services musagetes --query 'services[0].[taskDefinition, runningCount]' --output text)
[ "$runs" = "$def	1" ] || no "$commit did not start, this runs: $runs"
say "$commit is live"
