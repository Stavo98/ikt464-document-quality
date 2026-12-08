#!/usr/bin/env bash
# Run the Re3 hypothesis test (src.run_judge) in a detached tmux session, so it
# keeps running after you disconnect from the VPN / close the editor.
#
# Usage:
#   hypothesis_test/run_judge_tmux.sh start            start a run (settings below)
#   hypothesis_test/run_judge_tmux.sh status           is it running? last log lines + progress
#   hypothesis_test/run_judge_tmux.sh attach           watch it live (detach again: Ctrl-b, then d)
#   hypothesis_test/run_judge_tmux.sh stop             stop the run
#
# Settings (environment variables):
#   MODEL=ibm-granite/granite-4.1-8b   judge model         (default Qwen/Qwen2.5-7B-Instruct)
#   N=42                               number of papers    (default 42 = all annotated)
#   OUT=hypothesis_test/runs/<folder>  output folder; reuse an existing one to resume an
#                                      interrupted run (finished reviews are skipped)
#   EXTRA="--candidates 0"             extra run_judge arguments
#   SHUFFLE=1                          control run: each paper gets the comments of a
#                                      DIFFERENT paper; the folder name gets "random_<model>_seed<SEED>"
#   SEED=0                             random seed for SHUFFLE (default 0)
#   TEST=prev                          previous-revision test: each paper with its comments,
#                                      folder <time>_re3_prev-vs-noprev_withcomments_<model>,
#                                      once with and once without the previous revision
#                                      (suggestions and per-comment check off for both)
#   MEMLIMIT=29                        memguard limit in GB (default 27; container limit 32)
#   STREAM=1                           load the weights straight onto the GPU (text-only models):
#                                      RAM peak ~10 GB instead of ~weight size, so 14B models fit;
#                                      same outputs as a normal load
#   TEST=deficiencies                  deficiency test: the same pair WITHOUT reviewer comments;
#                                      only the problems the model finds itself are counted;
#                                      folder <time>_re3_prev-vs-noprev_nocomments_<model>
#   TEST=fullprev                      full-text test, no reviewer comments: both variants get the
#                                      whole final text and the same task; one also gets the
#                                      changed sentences (before and after) from the previous revision;
#                                      folder <time>_re3_fullprev-vs-noprev_nocomments_<model>
#
# Examples:
#   MODEL=ibm-granite/granite-4.1-8b hypothesis_test/run_judge_tmux.sh start
#   MODEL=ibm-granite/granite-4.1-8b SHUFFLE=1 hypothesis_test/run_judge_tmux.sh start
#   TEST=prev hypothesis_test/run_judge_tmux.sh start
#   TEST=deficiencies hypothesis_test/run_judge_tmux.sh start
#   TEST=fullprev hypothesis_test/run_judge_tmux.sh start
#
# Without tmux (e.g. after a workspace rebuild removed it) the run is started as a
# detached background process instead; status/stop still work, attach does not.
set -u
cd "$(dirname "$0")/.."

SESSION=judge
STATE=hypothesis_test/runs/.judge_current   # remembers the folder of the last started run
MODEL=${MODEL:-Qwen/Qwen2.5-7B-Instruct}
N=${N:-42}
EXTRA=${EXTRA:-}
SHUFFLE=${SHUFFLE:-0}
SEED=${SEED:-0}
TEST=${TEST:-}
MEMLIMIT=${MEMLIMIT:-27}  # memguard limit in GB
STREAM=${STREAM:-0}
VARIANTS="comments nocomments"

have_tmux() { command -v tmux >/dev/null 2>&1; }
running_pid() { pgrep -f "^[^ ]*python[0-9.]* -m src.run_judge" | head -1; }  # the python process, not memguard

case "${1:-}" in
start)
  if [ -n "$(running_pid)" ] || pgrep -f "src.run_pdf" >/dev/null; then
    echo "A model run is already active (only one at a time: the container has 32 GB RAM)."
    echo "Check it with: $0 status"
    exit 1
  fi
  if [ "$TEST" = prev ]; then
    VARIANTS="prev noprev"
    OUT=${OUT:-hypothesis_test/runs/$(date +%Y%m%d_%H%M%S)_re3_prev-vs-noprev_withcomments_${MODEL##*/}}
    case "$(basename "$OUT")" in *prev-vs-noprev*) ;; *) OUT="${OUT%/}_prev-vs-noprev_withcomments" ;; esac
    # suggestions and the per-comment check need a diff, so both variants run without them
    EXTRA="$EXTRA --candidates 0 --no-verify"
  elif [ "$TEST" = deficiencies ]; then
    VARIANTS="prev-nc noprev-nc"
    OUT=${OUT:-hypothesis_test/runs/$(date +%Y%m%d_%H%M%S)_re3_prev-vs-noprev_nocomments_${MODEL##*/}}
    case "$(basename "$OUT")" in *nocomments*|*deficiencies*) ;; *) OUT="${OUT%/}_prev-vs-noprev_nocomments" ;; esac
  elif [ "$TEST" = fullprev ]; then
    VARIANTS="fullprev-nc noprev-nc"
    OUT=${OUT:-hypothesis_test/runs/$(date +%Y%m%d_%H%M%S)_re3_fullprev-vs-noprev_nocomments_${MODEL##*/}}
    case "$(basename "$OUT")" in *fullprev-vs-noprev*) ;; *) OUT="${OUT%/}_fullprev-vs-noprev_nocomments" ;; esac
  elif [ "$SHUFFLE" = 1 ]; then
    OUT=${OUT:-hypothesis_test/runs/$(date +%Y%m%d_%H%M%S)_re3_random_${MODEL##*/}_seed$SEED}
    # same rule as run_judge: a shuffled run's folder name always says "random" and its seed
    case "$(basename "$OUT")" in *random*) ;; *) OUT="${OUT%/}_random" ;; esac
    case "$(basename "$OUT")" in *seed$SEED*) ;; *) OUT="${OUT%/}_seed$SEED" ;; esac
    EXTRA="$EXTRA --shuffle-comments --seed $SEED"
  else
    OUT=${OUT:-hypothesis_test/runs/$(date +%Y%m%d_%H%M%S)_re3_${MODEL##*/}}
  fi
  mkdir -p "$OUT"
  echo "$OUT" > "$STATE"
  LOG="$OUT/run.log"
  # The command goes into a script file instead of a quoted string: tmux + bash -c
  # nesting breaks inner quotes. The file is also a record of exactly what ran.
  RUNNER="$OUT/run.sh"
  {
    echo '#!/usr/bin/env bash'
    printf 'cd %q\n' "$PWD"
    echo 'export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false'
    [ "$STREAM" = 1 ] && echo 'export JUDGE_STREAM_LOAD=1'
    printf 'echo "started $(date "+%%F %%T") model=%s n=%s out=%s"\n' "$MODEL" "$N" "$OUT"
    printf 'hypothesis_test/memguard.sh %q -- nice -n 10 .venv/bin/python -m src.run_judge --dataset re3 --hypothesis --n %q --model %q --out-dir %q --variants %q %s\n' \
      "$MEMLIMIT" "$N" "$MODEL" "$OUT" "$VARIANTS" "$EXTRA"
    echo 'code=$?'
    echo 'echo "finished $(date "+%F %T") with exit code $code"'
  } > "$RUNNER"
  chmod +x "$RUNNER"
  if have_tmux; then
    tmux kill-session -t "$SESSION" 2>/dev/null
    tmux new-session -d -s "$SESSION" "bash $(printf %q "$RUNNER") 2>&1 | tee -a $(printf %q "$LOG")"
    echo "Started in tmux session '$SESSION'."
  else
    setsid nohup bash "$RUNNER" >> "$LOG" 2>&1 < /dev/null &
    echo "tmux not found: started as a background process (pid $!)."
  fi
  echo "  model:  $MODEL"
  [ "$SHUFFLE" = 1 ] && echo "  comments: SHUFFLED (control run, seed $SEED)"
  [ "$TEST" = prev ] && echo "  test: with vs without the previous revision (variants: $VARIANTS)"
  [ "$TEST" = deficiencies ] && echo "  test: deficiencies found without comments, with vs without the previous revision"
  [ "$TEST" = fullprev ] && echo "  test: full final text without comments, with vs without the changed sentences"
  echo "  output: $OUT"
  echo "  log:    $LOG"
  echo "Check progress any time with: $0 status"
  ;;
status)
  OUT=${OUT:-$(cat "$STATE" 2>/dev/null)}
  if [ -n "$(running_pid)" ]; then echo "RUNNING (pid $(running_pid))"; else echo "not running"; fi
  if [ -n "$OUT" ] && [ -d "$OUT" ]; then
    done=$(ls "$OUT"/*/*_review.md 2>/dev/null | wc -l)
    echo "output: $OUT"
    echo "reviews written: $done of $((N * 2)) (N=$N, 2 variants each)"
    echo "--- last log lines ---"
    grep -vE "Loading weights|it/s\]|^\s*$" "$OUT/run.log" 2>/dev/null | tail -5
  fi
  ;;
attach)
  if have_tmux && tmux has-session -t "$SESSION" 2>/dev/null; then
    tmux attach -t "$SESSION"
  else
    echo "No tmux session '$SESSION'. Use: $0 status"
  fi
  ;;
stop)
  pid=$(running_pid)
  have_tmux && tmux kill-session -t "$SESSION" 2>/dev/null
  pkill -f "hypothesis_test/memguard.sh [0-9]* -- nice -n 10 .venv/bin/python -m src.run_judge" 2>/dev/null
  [ -n "$pid" ] && kill "$pid" 2>/dev/null
  echo "stopped${pid:+ (pid $pid)}. Resume later with: OUT=$(cat "$STATE" 2>/dev/null) $0 start"
  ;;
*)
  sed -n '2,38p' "$0"
  exit 1
  ;;
esac
