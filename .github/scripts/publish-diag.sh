#!/usr/bin/env bash
# Publish the QEMU boot-test logs to a ci-diag-<firmware> branch.
#
# The repository is private, so job logs and artifacts need a signed-in
# session. A branch does not: anyone with the repo can `git fetch` it and read
# what the live system actually printed on its serial console.
#
# Called both while the guest is still booting (so progress can be followed)
# and once more when the test is over. The branch only ever holds the newest
# snapshot, hence the force-push.
set -uo pipefail

firmware=${1:?usage: publish-diag.sh <bios|uefi> <directory>}
src=${2:?usage: publish-diag.sh <bios|uefi> <directory>}

[ -d "$src" ] || exit 0
[ -n "${GITHUB_TOKEN:-}" ] || exit 0
[ -n "${GITHUB_REPOSITORY:-}" ] || exit 0

remote="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
work=$(mktemp -d)
cp -a "$src"/. "$work"/ 2>/dev/null
# The raw screenshots are re-creatable from the PNGs and can be several MB.
rm -f "$work"/*.ppm "$work"/*.sock

cd "$work" || exit 1
git init -q .
git config user.name 'd4rthv4der CI'
git config user.email 'ci@d4rthv4der.invalid'
{
    echo "firmware: $firmware"
    echo "commit: ${GITHUB_SHA:-unknown}"
    echo "updated: $(date -u +%FT%TZ)"
    ls -l | sed 's/^/  /'
} > STATUS.txt

git add -A
git commit -qm "Boot diagnostics ($firmware) ${GITHUB_SHA:0:7}" || exit 0
# Quiet first, so a token echo on failure is unlikely to be printed at all.
git push -q -f "$remote" "HEAD:refs/heads/ci-diag-$firmware" && exit 0
git push -f "$remote" "HEAD:refs/heads/ci-diag-$firmware"
