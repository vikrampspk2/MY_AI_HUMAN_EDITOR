#!/usr/bin/env bash
# Usage: status.sh "STATE" [logfile]. Commits STATUS.md so progress is readable from the repo.
set -u
body=/tmp/STATUS.md
{
  echo "# DEVI 70MM pipeline status"
  echo
  echo "- STATE: $1"
  echo "- RUN: ${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}"
  echo "- COMMIT: ${GITHUB_SHA}"
  echo "- UTC: $(date -u +%FT%TZ)"
  if [ -n "${2:-}" ] && [ -f "${2:-}" ]; then
    echo; echo '```'; grep -v '^[[:space:]]*$' "$2" | tail -n 45 | cut -c1-300; echo '```'
  fi
} > "$body"
repo=/tmp/status-repo
for attempt in 1 2 3; do
  rm -rf "$repo"
  git clone -q --depth 1 --branch "$GITHUB_REF_NAME" \
    "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" "$repo" &&
    cp "$body" "$repo/STATUS.md" &&
    git -C "$repo" -c user.name="github-actions[bot]" \
      -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -qam "ci: status $1" &&
    git -C "$repo" push -q && exit 0
  sleep $((attempt * 5))
done
echo "status push skipped"
exit 0
