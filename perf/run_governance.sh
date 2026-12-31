#!/bin/sh
# Measures what a governance policy in force costs, and what a second organisation on the same server costs, one run after
# another, so it can run unattended in one command:
#
#   perf/run_governance.sh <host-label> [extra run_profile.sh options]
#   PROD_HEALTH_URL=https://prod.example/health perf/run_governance.sh <host-label>
#
# A host that also serves production should have PROD_HEALTH_URL set (the runs stop if production slows) and be run in a quiet
# window; leave it unset on a dedicated host and pass --dedicated instead. A run that fails or aborts does not stop the ones
# after it: every run's outcome is listed at the end, and the exit status is non-zero if any failed. Each run is its own bundle
# directory under perf/results/<host-label>/.
#
# MODE=full uses more simulated users, longer measurements and three repeats (many hours); the default is the short form, with
# two repeats. ONLY="1 2" runs only the numbered runs.
#
# The runs: (1) to (3) the same records with no policy, with the product traceability policy (11 rules) and with that policy grown
# to 100 rules, at T2 and T3; (4) and (5) exports, import previews and bundles without and with the policy; (6) and (7) ten
# projects of one organisation, with no policy and with one that reaches three of them; (8) a parent project over its
# descendants; (9) and (10) the capacity climb over ten projects, in one organisation and split over two; (11) two organisations
# side by side.
set -u
here=$(cd "$(dirname "$0")" && pwd)
label=${1:?usage: perf/run_governance.sh <host-label> [options]}
shift
watch=""
[ -n "${PROD_HEALTH_URL:-}" ] && watch="--watch-url $PROD_HEALTH_URL"
case "${MODE:-quick}" in
    full) mode="--full --soak-minutes 0" ;;
    quick) mode="--quick --repeats 2" ;;
    *) echo "MODE is quick or full" >&2; exit 2 ;;
esac
common="$mode --workers 4 --max-load-per-core 3 --allow-heavy $watch"
reads="lists_by_type,links_mixed,write_steps,traceability_status,traceability_changes,governance_health,governance_health_checks,governance_health_snapshot,policy_moves,policy_reads,page_reads"
files="export_by_type,import_preview_by_type,bundle_export,org_bundle_export"
failed=0
summary=""

run() {
    number=$1
    name=$2
    shift 2
    case " ${ONLY:-$number} " in *" $number "*) ;; *) return ;; esac
    started=$(date +%s)
    echo "=== $number $name: $(date -u +%H:%M:%SZ)"
    # shellcheck disable=SC2086
    if "$here/run_profile.sh" "$label" $common "$@"; then
        outcome="ok     "
    else
        outcome="FAILED "
        failed=1
    fi
    minutes=$(( ($(date +%s) - started + 30) / 60 ))
    summary="$summary\n  $outcome $number $name (${minutes} min)"
}

run 1 "no policy (T2, T3)" --tiers T2,T3 --scenarios "$reads" "$@"
run 2 "product policy, 11 rules (T2, T3)" --tiers T2,T3 --policy product --scenarios "$reads,policy_files" "$@"
run 3 "product policy, 100 rules (T2, T3)" --tiers T2,T3 --policy product-100 --scenarios "$reads,policy_files" "$@"
run 4 "files, no policy (T2, T3)" --tiers T2,T3 --scenarios "$files" "$@"
run 5 "files, product policy (T2, T3)" --tiers T2,T3 --policy product --scenarios "$files" "$@"
run 6 "ten projects, no policy (T2)" --tiers T2 --breadth projects-10 --scenarios "$reads" "$@"
run 7 "ten projects, a policy on three (T2)" --tiers T2 --breadth projects-10 --policy product-share --scenarios "$reads" "$@"
run 8 "a parent over its descendants (T1)" --tiers T1 --breadth nested-3x5 --policy product --scenarios traceability_cross_project,policy_reads,page_reads "$@"
run 9 "capacity, one organisation (T2)" --tiers T2 --breadth projects-10 --policy product --scenarios capacity_mixed --capacity-users 16,32,64 "$@"
run 10 "capacity, two organisations (T2)" --tiers T2 --breadth orgs-2 --policy product --scenarios capacity_mixed --capacity-users 16,32,64 "$@"
run 11 "two organisations side by side (T2)" --tiers T2 --breadth orgs-2 --policy product --scenarios tenant_alone,tenant_beside_busy,tenant_beside_heavy "$@"

echo
echo "=== finished: $(date -u +%H:%M:%SZ)"
printf "%b\n" "$summary"
echo "bundles: ls -td perf/results/$label/*/"
exit $failed
