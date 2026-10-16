#!/usr/bin/env bash
# Throwaway test runner: runs every hypothesis variant.
# Usage: hypothesis_test/run_all.sh [max_parallel]   (default 1)
#        ONLY="audi mazda" hypothesis_test/run_all.sh  (only these documents)
#        MODEL=<hugging face id> hypothesis_test/run_all.sh            (judge model; default Qwen2.5-7B)
#        VARIANTS="comments nocomments" hypothesis_test/run_all.sh     (subset of variants)
# Output: hypothesis_test/runs/<timestamp>_<model>/<doc>_<variant>/ plus one .log per run.
set -u
cd "$(dirname "$0")/.."

# The container has a 32 GB RAM limit and each run passes a ~16 GB model through
# RAM on its way to the GPU, so more than one run at a time gets the whole
# container killed. Raise max_parallel only on a machine with more memory.
JOBS=${1:-1}
# keep the editor responsive: few CPU threads, low priority
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false
MODEL=${MODEL:-Qwen/Qwen2.5-7B-Instruct}
VARIANTS=${VARIANTS:-comments nocomments noprev}
OUT="hypothesis_test/runs/$(date +%Y%m%d_%H%M%S)_${MODEL##*/}"
PY=.venv/bin/python
P=dataset/pdf
C=dataset/comments
mkdir -p "$OUT"

# Every document gets the same three variants, so results line up for comparison:
#   comments   - before + after + reviewer comments
#   nocomments - before + after
#   noprev     - after only
# name | before | after | comments
DOCS=(
  "mazda|$P/Mazda - REV A.pdf|$P/Mazda - REV B.pdf|$C/mazda_comments.md"
  "audi|$P/Audi - REV A.pdf|$P/Audi - REV B.pdf|$C/audi_comments.md"
  "flaubert|$P/1912.05372v1.pdf|$P/1912.05372v2.pdf|$C/1912.05372_comments.md"
  "nasa|$P/Nasa standard - REV A.pdf|$P/Nasa standard - REV B.pdf|$C/nasa_comments.md"
)

RUNS=()
for d in "${DOCS[@]}"; do
  IFS='|' read -r name before after comment <<< "$d"
  if [ -n "${ONLY:-}" ]; then
    [[ " $ONLY " == *" $name "* ]] || continue
  fi
  for v in $VARIANTS; do
    case $v in
      comments)   RUNS+=("${name}_comments|$before|$after|$comment") ;;
      nocomments) RUNS+=("${name}_nocomments|$before|$after|") ;;
      noprev)     RUNS+=("${name}_noprev|none|$after|") ;;
    esac
  done
done

run() {
  IFS='|' read -r name before after comment <<< "$1"
  local dir="$OUT/$name"
  local args=(--before "$before" --after "$after" --out-dir "$dir" --model "$MODEL")
  [ -n "$comment" ] && args+=(--comment "$comment")
  local start=$SECONDS
  if nice -n 10 "$PY" -m src.run_pdf "${args[@]}" > "$OUT/$name.log" 2>&1; then
    echo "done  $name ($((SECONDS - start))s)"
  else
    echo "FAIL  $name ($((SECONDS - start))s) - see $OUT/$name.log"
  fi
}

echo "running ${#RUNS[@]} tests with $MODEL, $JOBS at a time -> $OUT"
for r in "${RUNS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
  run "$r" &
done
wait
echo "all done -> $OUT"
