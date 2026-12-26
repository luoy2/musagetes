#!/bin/sh
# Builds the image of a commit on a Linux machine and puts it into the registry: cloud/image.sh LINUX [COMMIT], as the role musagetes-release.
# LINUX is what ssh calls it: an ARM machine with Docker, or one whose Docker can run ARM. It gets the files of the commit and a login for twelve hours, which goes again; no key of AWS.
set -eu
[ $# = 1 ] || [ $# = 2 ] || { sed -n '2,3s/^# //p' "$0"; exit 2; }
linux=$1; cd "$(dirname "$0")/.."; export AWS_REGION=us-east-1 AWS_PAGER=""
no() { echo "image: $*" >&2; exit 1; }
commit=$(git rev-parse --verify "${2:-HEAD}^{commit}"); registry=$(aws sts get-caller-identity --query Account --output text).dkr.ecr.$AWS_REGION.amazonaws.com; image=$registry/musagetes:$commit
if had=$(aws ecr describe-images --repository-name musagetes --image-ids "imageTag=$commit" 2>&1); then echo "image: $commit is there already"; exit 0; fi
case $had in *ImageNotFoundException*) ;; *) no "$had";; esac

here=$(mktemp -d); far=$(ssh "$linux" mktemp -d); trap 'rm -rf "$here"; ssh "$linux" "rm -rf $far"' EXIT
git archive -o "$here/src.tar" "$commit" -- . ':!private'
ssh "$linux" "mkdir $far/src && tar -x -C $far/src" <"$here/src.tar"
ssh "$linux" "docker build --platform linux/arm64 --provenance=false --sbom=false -t $image $far/src"
ssh "$linux" "docker run --rm --platform linux/arm64 --entrypoint sh $image -ec 'musagetes --help >/dev/null; ffmpeg -version | head -1; pg_dump --version'"       # it starts, and what the program calls is there
aws ecr get-login-password >"$here/login"
ssh "$linux" "DOCKER_CONFIG=$far/docker docker login --username AWS --password-stdin $registry" <"$here/login"
ssh "$linux" "DOCKER_CONFIG=$far/docker docker push $image"
echo "image: $commit"
