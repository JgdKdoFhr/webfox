#!/usr/bin/env bash
# The switch to a public repository (#55; order and manual steps: docs/MAINTAINING.md, "Going public").
# Needs gh, logged in as the owner. Shows what it would do; changes something only with --apply.
#
#   tools/gh-go-public.sh before [--apply]   while still private: remove the self-hosted runner (#29) and delete every
#                                            workflow run with a job on it - its logs show the build machine's home
#                                            directory and name, and a public repository's logs are public
#   tools/gh-go-public.sh after [--apply]    once public: private vulnerability reporting (#30), secret scanning and
#                                            push protection, approval for workflows from forks and a ruleset for
#                                            main (#32), then the first build on GitHub's runners (#29)
#
# Before "before": take the tester or release IPK from CI first (tools/beta-ipk.sh) - deleting a run deletes its
# artifacts. The social preview (#31) is a manual step (no API).
set -euo pipefail
REPO=${FXW_REPO:-JgdKdoFhr/webfox}
stage=${1:-}
apply=false
[[ ${2:-} == --apply ]] && apply=true
[[ $stage == before || $stage == after ]] || { sed -n '2,13p' "$0"; exit 2; }

run() {  # run "$@" with --apply, otherwise only print it
  if $apply; then "$@"; else printf '   would run: %s\n' "$*"; fi
}

private=$(gh api "repos/$REPO" --jq .private)

if [[ $stage == before ]]; then
  [[ $private == true ]] || echo "WARNING: $REPO is already public - its logs may already have been visible"
  echo "== self-hosted runners"
  gh api "repos/$REPO/actions/runners" --jq '.runners[] | "\(.id) \(.name) \(.status)"' | while read -r id name status; do
    echo "   runner $id ($name, $status)"
    run gh api -X DELETE "repos/$REPO/actions/runners/$id"
  done
  echo "== workflow runs with a job on a runner that is not GitHub's"
  runs=()
  while read -r id; do
    # GitHub's hosted runners are named "GitHub Actions <n>"; skipped jobs have no runner
    if gh api "repos/$REPO/actions/runs/$id/jobs" --paginate \
        --jq '.jobs[] | .runner_name // "" | select(. != "" and (startswith("GitHub Actions") | not))' | grep -q .; then
      runs+=("$id")
    fi
  done < <(gh api "repos/$REPO/actions/runs" --paginate --jq '.workflow_runs[].id')
  echo "   ${#runs[@]} runs"
  for id in "${runs[@]}"; do
    run gh api -X DELETE "repos/$REPO/actions/runs/$id" --silent
  done
  $apply || echo "(dry run: nothing changed; add --apply)"
  exit 0
fi

# after
[[ $private == false ]] || { echo "$REPO is still private: switch the visibility first (docs/MAINTAINING.md)"; exit 1; }
echo "== private vulnerability reporting (#30)"
run gh api -X PUT "repos/$REPO/private-vulnerability-reporting" --silent
echo "== secret scanning and push protection"
run gh api -X PATCH "repos/$REPO" --silent --input - <<'EOF'
{"security_and_analysis": {"secret_scanning": {"status": "enabled"},
                           "secret_scanning_push_protection": {"status": "enabled"}}}
EOF
echo "== workflows from forks need the owner's approval (#32)"
run gh api -X PUT "repos/$REPO/actions/permissions/fork-pr-contributor-approval" --silent \
  -f approval_policy=all_external_contributors
echo "== rulesets for main (releases, merge commits) and develop (squash): no deletion, no force push, changes by pull"
echo "   request with green lint + secrets checks; the owner (admin role) can bypass this only inside a pull request"
for rule in main:merge develop:squash; do
  branch=${rule%:*} method=${rule#*:}
  if gh api "repos/$REPO/rulesets" --jq '.[].name' | grep -qx "$branch"; then
    echo "   ruleset '$branch' exists already"
    continue
  fi
  run gh api -X POST "repos/$REPO/rulesets" --silent --input - <<EOF
{"name": "$branch", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/heads/$branch"], "exclude": []}},
 "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}],
 "rules": [
   {"type": "deletion"},
   {"type": "non_fast_forward"},
   {"type": "pull_request", "parameters": {"allowed_merge_methods": ["$method"], "required_approving_review_count": 0,
     "dismiss_stale_reviews_on_push": false, "require_code_owner_review": false, "require_last_push_approval": false,
     "required_review_thread_resolution": false}},
   {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": false,
     "required_status_checks": [{"context": "lint"}, {"context": "secrets"}]}}
 ]}
EOF
done
echo "== ruleset for version tags (v*): can be created, but not moved or deleted, no bypass"
if gh api "repos/$REPO/rulesets" --jq '.[].name' | grep -qx "version tags"; then
  echo "   ruleset 'version tags' exists already"
else
  run gh api -X POST "repos/$REPO/rulesets" --silent --input - <<'EOF'
{"name": "version tags", "target": "tag", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
 "bypass_actors": [], "rules": [{"type": "deletion"}, {"type": "update"}, {"type": "non_fast_forward"}]}
EOF
fi
echo "== first build on GitHub's runners (#29: record duration and disk use there)"
run gh workflow run firefox-webos-hosted.yml -R "$REPO"
$apply || echo "(dry run: nothing changed; add --apply)"
