#!/bin/bash
PAT=$(grep -o 'ghp_[A-Za-z0-9]*' ~/workspace/github2-2010loton | head -1)
API=https://api.github.com/repos/2010loton-rgb/proxy-check-es
for i in $(seq 1 40); do
  RUN=$(curl -s -H "Authorization: token $PAT" "$API/actions/runs?per_page=1" | python3 -c "import json,sys; r=json.load(sys.stdin)['workflow_runs'][0]; print(r['id'], r['status'], r['conclusion'])" 2>/dev/null)
  echo "poll $i: $RUN"
  case "$RUN" in *completed*) break;; esac
  sleep 30
done
RID=$(echo $RUN | awk '{print $1}')
echo "RUN: $RUN"
AID=$(curl -s -H "Authorization: token $PAT" "$API/actions/runs/$RID/artifacts" | python3 -c "import json,sys; a=json.load(sys.stdin)['artifacts']; print(a[0]['id'] if a else '')" 2>/dev/null)
if [ -n "$AID" ]; then
  curl -sL -H "Authorization: token $PAT" "$API/actions/artifacts/$AID/zip" -o /tmp/es-art.zip
  cd /tmp && rm -rf es-art && mkdir es-art && cd es-art && unzip -qo /tmp/es-art.zip && echo ===RESULTS=== && cat results.txt
fi
