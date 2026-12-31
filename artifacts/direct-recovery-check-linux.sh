set -euo pipefail
umask 077
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
python3 -B -m unittest discover -s tests -p test_recovery_evidence.py
python3 -B -m unittest discover -s tests -p test_community_scope.py
python3 -I -B tests/check_offline_release.py --source . --output "$scratch/preview" --source-revision 90eb0b09e849fbed9e8a805440f8549c79662997
cat "$scratch/preview/release-check.json"