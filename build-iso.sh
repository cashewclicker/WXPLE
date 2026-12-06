#!/bin/bash
set -euo pipefail

# Host entrypoint: builds the Ubuntu 26.04 LTS (Resolute) build container image with Podman
# and runs scripts/build-wxple-iso.sh to produce windows-xp-linux-edition-1.0-amd64.iso.

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE_NAME="localhost/wxple-builder:resolute"

echo "==> Building container image $IMAGE_NAME ..."
podman build -t "$IMAGE_NAME" -f "$ROOT_DIR/container/Containerfile" "$ROOT_DIR/container"

echo "==> Running WXPLE ISO build in Podman..."
podman run --rm \
    --privileged \
    --security-opt label=disable \
    -v "$ROOT_DIR:/work" \
    -w /work \
    "$IMAGE_NAME" \
    bash /work/scripts/build-wxple-iso.sh
