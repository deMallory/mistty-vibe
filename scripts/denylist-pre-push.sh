#!/bin/sh
# Denylist pre-push guard for the deMallory/mistty fork. Git hands the pushed
# ranges to this hook on stdin; publish/leak_guard.py reads them, scans the
# new commits against the denylist and gitleaks, and refuses the push on any
# hit. The denylist lives outside the repo, never committed: it comes from the
# path in $MISTTY_DENYLIST, default ~/.mistty3/denylist.txt. When that file is
# missing the guard prints a warning and lets the push through.
#
# Install once per clone, from the repo root:
#   printf '#!/bin/sh\nexec sh "%s/scripts/denylist-pre-push.sh"\n' "$PWD" > .git/hooks/pre-push
#   chmod +x .git/hooks/pre-push
exec python3 "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)/publish/leak_guard.py" push
