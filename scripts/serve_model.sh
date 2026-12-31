#!/usr/bin/env bash
# Serves one of the two open models on localhost:8080 with llama.cpp, on the CPU. This is how the results were made.
# Usage: scripts/serve_model.sh first|second|alone
# alone is the second model again, for "apmatch baseline". There it likes to think out loud first, so its text is not split
# into thoughts and answer, and the JSON schema holds from the first character.
# Needs Docker, curl and python3. Models: Qwen3 1.7B and Qwen3 4B Instruct 2507 (Apache 2.0), 4 bit, from Docker Hub.
set -euo pipefail
extra=()
case "${1:-first}" in
  first) tag=1.7b-q4_K_M ;;
  second) tag=4b-instruct-2507-q4_K_M ;;
  alone) tag=4b-instruct-2507-q4_K_M; extra=(--reasoning-format none) ;;
  *) echo "first, second or alone?" >&2; exit 1 ;;
esac
dir="${MODEL_DIR:-models}"; mkdir -p "$dir"; file="$dir/qwen3-$tag.gguf"
if [ ! -f "$file" ]; then
  api=https://registry-1.docker.io/v2/ai/qwen3
  token=$(curl -fsS "https://auth.docker.io/token?service=registry.docker.io&scope=repository:ai/qwen3:pull" |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
  digest=$(curl -fsS -H "Authorization: Bearer $token" -H "Accept: application/vnd.oci.image.manifest.v1+json" \
    "$api/manifests/$tag" | python3 -c 'import json,sys
print(next(l["digest"] for l in json.load(sys.stdin)["layers"] if "weight" in l["mediaType"] or "gguf" in l["mediaType"]))')
  curl -fL -o "$file.part" -H "Authorization: Bearer $token" "$api/blobs/$digest"
  echo "${digest#sha256:}  $file.part" | sha256sum -c -
  mv "$file.part" "$file"
fi
docker rm -f apmatch-llm >/dev/null 2>&1 || true
docker run -d --name apmatch-llm -p 127.0.0.1:8080:8080 -v "$(cd "$dir" && pwd):/models:ro" \
  --entrypoint /usr/lib/ollama/llama-server ollama/ollama:0.40.26 \
  --model "/models/$(basename "$file")" --host 0.0.0.0 --port 8080 -c 4096 -np 1 --reasoning-budget 0 "${extra[@]}" >/dev/null
until curl -fs localhost:8080/health >/dev/null; do sleep 1; done
echo "Ready. export LLM_BASE_URL=http://localhost:8080/v1"
