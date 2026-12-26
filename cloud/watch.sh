#!/bin/sh
# Makes the stack that watches, or brings it to what watch.yaml says now: cloud/watch.sh, as the role musagetes-setup, after stack.sh and the first release.sh.
# The first time it reads the address for the mail of the budget from stdin; later it keeps the one it has.
set -eu
[ $# = 0 ] || { sed -n '2,3s/^# //p' "$0"; exit 2; }
cd "$(dirname "$0")"; export AWS_REGION=us-east-1 AWS_PAGER=""
no() { echo "watch: $*" >&2; exit 1; }
umask 077; t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
state() { aws cloudformation describe-stacks --stack-name musagetes-watch --query 'Stacks[0].StackStatus' --output text; }

aws cloudformation describe-stacks --stack-name musagetes --query 'Stacks[0]' >"$t/stack" || no "first cloud/stack.sh"
domain=$(jq -r '.Parameters[] | select(.ParameterKey == "Domain").ParameterValue' "$t/stack")
cert=$(aws acm list-certificates --certificate-statuses ISSUED --query "CertificateSummaryList[?DomainName=='api.$domain'].CertificateArn | [0]" --output text); case $cert in arn:*) ;; *) no "no certificate for api.$domain";; esac
image=$(aws ecs describe-task-definition --task-definition musagetes --query 'taskDefinition.containerDefinitions[0].image' --output text)
who=arn:aws:iam::$(aws sts get-caller-identity --query Account --output text):user/musagetes

do=create-stack
if was=$(state 2>&1); then
  case $was in *_IN_PROGRESS) no "it is being changed: $was";; ROLLBACK_COMPLETE|DELETE_FAILED|ROLLBACK_FAILED) no "the first try failed. Look at it, then: aws cloudformation delete-stack --stack-name musagetes-watch";; esac
  do=update-stack; echo '{"ParameterKey": "Mail", "UsePreviousValue": true}' >"$t/mail"
else
  case $was in *"does not exist"*) ;; *) no "$was";; esac
  jq -Rs 'rtrimstr("\n") | if test("^[^@\\s]+@[^@\\s]+$") then {ParameterKey: "Mail", ParameterValue: .} else error("the address for the mail of the budget comes on stdin") end' >"$t/mail" || no "nothing was made"
fi
# In a file, and not in the list of processes
jq --arg cert "$cert" --arg image "$image" --arg who "$who" --slurpfile mail "$t/mail" '(.Outputs | map({(.OutputKey): .OutputValue}) | add) as $o |
  {Cluster: $o.Cluster, Service: $o.Service, LoadBalancer: $o.BalancerFullName, TargetGroup: $o.TargetsFullName, LogGroup: $o.LogGroup, Bucket: $o.Bucket, Certificate: $cert, Image: $image, WatchedBy: $who} |
  if any(.[]; . == null) then error("the stack musagetes does not say all") else to_entries | map({ParameterKey: .key, ParameterValue: .value}) + $mail end' "$t/stack" >"$t/parameters"
if said=$(aws cloudformation "$do" --stack-name musagetes-watch --template-body file://watch.yaml --capabilities CAPABILITY_NAMED_IAM --tags Key=project,Value=musagetes --parameters "file://$t/parameters" 2>&1); then
  while sleep "${PAUSE:-10}"; do
    now=$(state)
    case $now in
      CREATE_COMPLETE|UPDATE_COMPLETE) break;;
      *_COMPLETE_CLEANUP_IN_PROGRESS) ;;
      *ROLLBACK_COMPLETE|*_FAILED) aws cloudformation describe-stack-events --stack-name musagetes-watch --query 'StackEvents[?contains(ResourceStatus, `FAILED`)].[LogicalResourceId,ResourceStatusReason]' --output text | head -20 >&2; no "$now";;
    esac
  done
else case $said in *"No updates are to be performed"*) echo "watch: nothing to change";; *) no "$said";; esac; fi

# The budget counts by the mark `project`. Amazon knows a mark some hours after something carries it, and counts from when it is switched on.
mark=$(aws ce list-cost-allocation-tags --tag-keys project --query 'CostAllocationTags[0].Status' --output text)
[ "$mark" != Inactive ] || { failed=$(aws ce update-cost-allocation-tags-status --cost-allocation-tags-status TagKey=project,Status=Active --query 'Errors[].Message' --output text); case $failed in ""|None) mark=Active;; *) no "the mark: $failed";; esac; }
[ "$mark" = Active ] || { echo "watch: done, but THE BUDGET STILL COUNTS NOTHING: Amazon does not know the mark \`project\` yet. Once more tomorrow: cloud/watch.sh"; exit 3; }
echo "watch: done, and the budget counts"
