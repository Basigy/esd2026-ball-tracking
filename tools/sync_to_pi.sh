#!/usr/bin/env bash
# Copy the committed tree (git archive HEAD) + model to the Pi demo folder by scp.
# Never overwrites measured configs on the Pi (axis-limits.json, pointer-*.json).
#   bash tools/sync_to_pi.sh [host] [remote_dir]
set -euo pipefail
HOST=${1:-labpi}
DEST=${2:-esd-demo-1215}
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain -- src hw tools configs tests)" ] || { echo "Commit code first (git archive ships HEAD only)"; exit 1; }
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
git archive HEAD src hw tools configs tests requirements-ncnn.txt | tar -x -C "$STAGE"
git rev-parse HEAD > "$STAGE/SOURCE_REVISION"
mkdir -p "$STAGE/.local/models/yolo26n_ncnn_model"
cp .local/models/yolo26n_ncnn_model/{model.ncnn.param,model.ncnn.bin,metadata.yaml} "$STAGE/.local/models/yolo26n_ncnn_model/"
(cd "$STAGE" && find src hw tools configs tests -type f ! -name 'axis-limits.json' ! -name 'pointer-*.json' -print0 \
  | sort -z | xargs -0 shasum -a 256 > MANIFEST.sha256)
if ssh "$HOST" "test -f $DEST/configs/axis-limits.json"; then
  echo "Keeping the Pi's measured configs/axis-limits.json"
  rm "$STAGE/configs/axis-limits.json"
fi
rm -f "$STAGE"/configs/pointer-*.json
ssh "$HOST" "mkdir -p $DEST"
scp -q -r "$STAGE"/. "$HOST:$DEST/"
echo "Synced $(cat "$STAGE/SOURCE_REVISION" | cut -c1-7) to $HOST:$DEST ($(wc -l < "$STAGE/MANIFEST.sha256") code files)"
