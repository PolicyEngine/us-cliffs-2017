#!/bin/zsh
# Cliff counts for other changes in earnings (scripts/earnings_changes.py), part by part.
# Each process runs one raise and the cut of the same size: memory grows with the branches
# one process builds, and two changes (four branches) match the final runs' footprint (about
# 11 GB). A rerun resumes from each change with an incomplete or stale pair of files. Set CLIFFS_RUNNER or a
# .runner file to queue the runs (scripts/runner.zsh).
# A part stops at its first failed batch. If its $1,000 raise didn't reproduce the committed
# part, the script skips the part until you delete that change's file and rerun. It exits 1 if any
# part stopped.
# Then: python scripts/earnings_changes_summary.py [--years 2017]
# usage: scripts/run_earnings_changes.sh <years, comma-separated> <part indices, comma-separated>
#   e.g. scripts/run_earnings_changes.sh 2017,2025 0,1 & scripts/run_earnings_changes.sh 2017,2025 2,3
set -u
Y=${1:?years}; I=${2:?part indices}
# The sizes asked about first ($5,000 and 1%), so a partial summary can answer them early.
BATCHES=(+1000,-1000 +5000,-5000 +1%,-1% +2000,-2000 +10%,-10%)
cd ${0:A:h}/..
source scripts/runner.zsh
mkdir -p logs

stopped=0
for y in ${(s:,:)Y}; do
  for i in ${(s:,:)I}; do
    n=0
    for b in $BATCHES; do
      n=$((n+1))
      state=$(.venv/bin/python scripts/earnings_changes.py --year $y --part $i --changes=$b --todo 2>&1)
      if [[ $? -ne 0 || "$state" != <-> ]]; then
        echo "$(date -u +%FT%TZ) stop $y part $i: couldn't determine batch state ($state)" | tee -a logs/earnings_changes.log
        stopped=1; break
      fi
      if [ "$state" = 0 ]; then
        echo "$(date -u +%FT%TZ) skip $y part $i batch $n ($b): done" | tee -a logs/earnings_changes.log; continue
      fi
      echo "$(date -u +%FT%TZ) start $y part $i batch $n ($b)" | tee -a logs/earnings_changes.log
      run cliffs-changes-$y-p$i-b$n .venv/bin/python scripts/earnings_changes.py --year $y --part $i --changes=$b \
        >> logs/earnings_changes_${y}_p4_${i}_s0.log 2>&1
      rc=$?
      echo "$(date -u +%FT%TZ) end $y part $i batch $n rc=$rc" | tee -a logs/earnings_changes.log
      if [ $rc -ne 0 ]; then
        echo "$(date -u +%FT%TZ) stop $y part $i: batch $n failed; rerun the script to resume from it" | tee -a logs/earnings_changes.log
        stopped=1; break
      fi
    done
  done
done
exit $stopped
