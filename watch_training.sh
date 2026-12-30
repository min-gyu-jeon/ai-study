#!/bin/bash
# 학습 진행 상황을 5초마다 보여준다. Ctrl+C로 종료해도 학습은 계속된다.
# 사용법: ./watch_training.sh [실행 이름] [전체 에폭]
RUN=${1:-boat-model-v1}; TOTAL=${2:-50}
CSV="$(dirname "$(readlink -f "$0")")/runs/$RUN/results.csv"
show() {
  echo "$RUN  $(date +%T)"
  awk -F, -v t="$TOTAL" 'NR>1{e=$1; s=($2>p?$2-p:$2); p=$2; line[NR]=sprintf("%3d/%d  mAP50 %.3f  mAP50-95 %.3f  재현율 %.3f",$1,t,$8,$9,$7)}
    END{for(i=(NR>11?NR-9:2);i<=NR;i++)print line[i]; if(e)printf "남은 시간 약 %d분\n",(t-e)*s/60}' "$CSV"
  nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader | sed 's/^/GPU /'
}
[ "$ONCE" ] && { show; exit; }
while true; do clear; show; sleep 5; done
