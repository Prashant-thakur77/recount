#!/usr/bin/env bash
# Give an image already in ECR a `keep-` tag. The lifecycle policy in infra/aws-setup.sh never
# expires an image tagged `keep-`, so the live image and the rollback image always stay.
#
#   infra/keep-image.sh <repository-name> <imageDigest=sha256:...|imageTag=...> <keep-tag>
#
# Retagging follows the ECR guide: read the image's manifest and put it again under the new tag.
set -euo pipefail
repository=$1
image_id=$2
tag=$3

manifest=$(aws ecr batch-get-image --repository-name "$repository" --image-ids "$image_id" \
  --query 'images[0].imageManifest' --output text)
if [ -z "$manifest" ] || [ "$manifest" = "None" ]; then
  echo "::error::Image $image_id is not in ECR repository $repository"
  exit 1
fi
media_type=$(aws ecr batch-get-image --repository-name "$repository" --image-ids "$image_id" \
  --query 'images[0].imageManifestMediaType' --output text)
args=(--repository-name "$repository" --image-tag "$tag" --image-manifest "$manifest")
if [ -n "$media_type" ] && [ "$media_type" != "None" ]; then
  args+=(--image-manifest-media-type "$media_type")
fi
if ! out=$(aws ecr put-image "${args[@]}" 2>&1); then
  case "$out" in
    *ImageAlreadyExistsException*) ;; # the image already carries this tag
    *) echo "$out"; exit 1 ;;
  esac
fi
echo "tagged $image_id as $tag"
