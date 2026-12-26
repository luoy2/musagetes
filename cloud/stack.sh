#!/bin/sh
# Makes the stack, or brings it to what stack.yaml says now: cloud/stack.sh DOMAIN BUCKET, as the role musagetes-setup.
# What runs goes on running: the version and the number of containers are taken from the service as it is.
set -eu
[ $# = 2 ] || { sed -n '2,3s/^# //p' "$0"; exit 2; }
domain=$1 bucket=$2; cd "$(dirname "$0")"; export AWS_REGION=us-east-1 AWS_PAGER=""
no() { echo "stack: $*" >&2; exit 1; }
state() { aws cloudformation describe-stacks --stack-name musagetes --query 'Stacks[0].StackStatus' --output text; }

# A domain may say who can make certificates for it. If it does and leaves Amazon out, the certificate fails, also when it is renewed.
caa=$(dig +short CAA "$domain") || no "dig does not work here"
case $caa in ''|*amazon*) ;; *) no "$domain lets only others make certificates:
$caa
First, for amazon.com and once more for letsencrypt.org, which Vercel needs: vercel dns add $domain '@' CAA '0 issue \"amazon.com\"'";; esac

tasks=0 image=none do=create-stack
if was=$(state 2>&1); then
  case $was in *_IN_PROGRESS) no "it is being changed: $was";; ROLLBACK_COMPLETE|DELETE_FAILED|ROLLBACK_FAILED) no "the first try failed. Look at it, then: aws cloudformation delete-stack --stack-name musagetes";; esac
  do=update-stack
  runs=$(aws ecs describe-services --cluster musagetes --services musagetes --query 'services[0].[desiredCount,taskDefinition]' --output text)
  read -r tasks task <<END
$runs
END
  case $tasks in 0|1) ;; *) no "the service does not say how many run: $runs";; esac
  image=$(aws ecs describe-task-definition --task-definition "$task" --query 'taskDefinition.containerDefinitions[0].image' --output text); image=${image##*:}
else case $was in *"does not exist"*) ;; *) no "$was";; esac; fi

if ! said=$(aws cloudformation "$do" --stack-name musagetes --template-body file://stack.yaml --capabilities CAPABILITY_NAMED_IAM --tags Key=project,Value=musagetes --parameters \
    "ParameterKey=Domain,ParameterValue=$domain" "ParameterKey=Bucket,ParameterValue=$bucket" "ParameterKey=Image,ParameterValue=$image" "ParameterKey=Tasks,ParameterValue=$tasks" 2>&1); then
  case $said in *"No updates are to be performed"*) echo "stack: nothing to change"; do=;; *) no "$said";; esac
fi
told=
while [ "$do" ] && sleep "${PAUSE:-15}"; do
  now=$(state)
  case $now in
    CREATE_COMPLETE|UPDATE_COMPLETE) break;;
    *_COMPLETE_CLEANUP_IN_PROGRESS) ;;
    *ROLLBACK_COMPLETE|*_FAILED)
      aws cloudformation describe-stack-events --stack-name musagetes --query 'StackEvents[?contains(ResourceStatus, `FAILED`)].[LogicalResourceId,ResourceStatusReason]' --output text | head -20 >&2; no "$now";;
  esac
  [ -z "$told" ] || continue
  cert=$(aws acm list-certificates --certificate-statuses PENDING_VALIDATION --query "CertificateSummaryList[?DomainName=='api.$domain'].CertificateArn | [0]" --output text)
  case $cert in arn:*) ;; *) continue;; esac
  record=$(aws acm describe-certificate --certificate-arn "$cert" --query 'Certificate.DomainValidationOptions[0].ResourceRecord.[Name,Value]' --output text)
  read -r name value <<END
$record
END
  case $name in _*) echo "stack: it waits for this record, within the hour: vercel dns add $domain ${name%".$domain."} CNAME $value"; told=yes;; esac
done
aws cloudformation describe-stacks --stack-name musagetes --query 'Stacks[0].Outputs[].[OutputKey,OutputValue]' --output text
echo "stack: done. Once: vercel dns add $domain api CNAME, with BalancerAddress and a dot at its end"
