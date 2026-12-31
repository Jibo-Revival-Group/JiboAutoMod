# Conversion preparation: plan and export

This is the first offline orchestration contract for the easy-button conversion
flow. It connects an explicit hosting choice to supplied device audit and
recovery evidence. It does not detect a robot, verify backup bytes, patch storage,
change a firewall, register ownership or contact a provider. Apply is unavailable
even when all preparation fields are present. The existing device writer is
unchanged.

## Windows, macOS and Linux

See the [Dev host support matrix](host-support.md) to distinguish this portable
planner from the unfinished interactive device adapters and older launchers.

Use Python 3.9 or newer from the repository root. This command has no external
Python dependencies and does not import the exploit, USB or GUI code:

```powershell
# Windows
py -3 conversion_plan.py --inventory inventory.json --target target.json --output plan-001.json
```

```bash
# macOS or Linux
python3 conversion_plan.py --inventory inventory.json --target target.json --output plan-001.json
```

The output must be a new file in an existing directory. Exit 0 means export
succeeded; inspect `preparationBlockers`. Exit 2 means invalid input or an
existing/unwritable output. No existing plan is overwritten. Standard output
contains the canonical plan hash and bounded status fields, not input paths or
credentials. A future GUI can consume the same `plan()` contract.

When your server's setup tool supplies an independently verified target file
SHA-256, add `--target-file-sha256 TARGET_FILE_SHA256`. Use the 64 lowercase
hex characters from that verification. The planner checks the exact bytes
it reads and refuses a mismatch before creating the plan. The plan's
`targetSha256` identifies the parsed target in canonical JSON. To pin the
file, use the verified file hash.

Cross-OS contract tests cover plan/export behavior. They are not USB-driver,
exploit, hardware conversion, recovery or installed-runtime certification.
Host prerequisites and the selected writer's actual support remain separate.

## Inputs

Supply `openjibo.conversion-inventory.v1` with exactly these fields:

| Field | Value |
| --- | --- |
| `schema` | `openjibo.conversion-inventory.v1` |
| `deviceFingerprintSha256` | 64 lowercase hex characters identifying the audited device evidence |
| `releaseFamily` | `oobe`, `pegasus-v1`, `v2` or `unknown` |
| `observedAtUtc` | UTC ISO timestamp with `Z` or `+00:00` |
| `auditEvidenceSha256` | Hash of the retained audit evidence |
| `backups` | Up to three distinct `{ "kind", "sha256", "sizeBytes" }` records |

Backup kinds are `calibration`, `affected-storage` and `full-storage`. Each
record needs a real retained artifact hash and positive integer size. Planning
requires calibration evidence and affected-storage or full-storage evidence;
missing evidence and an unknown release produce blockers. Do not fill hashes
with invented placeholders to imply readiness. This tool cannot authenticate
supplied evidence, determine its freshness, or check that it belongs to the
robot; those remain explicit pre-apply gates.

Use the separate [retained recovery file check](recovery-file-check.md) to read
actual backup bytes against this inventory and export a path-free receipt. It
verifies file hash/size at check time, while robot association, restore testing,
fresh native audit and apply readiness remain separate gates.

For isolated self-hosting, a target input can be:

```json
{
  "schema": "openjibo.conversion-target.v1",
  "mode": "isolated",
  "providerId": "self-hosted",
  "apiOrigin": "http://192.0.2.20:8080"
}
```

The address is a documentation example; replace it with the selected server's
robot-reachable origin. Origins cannot contain credentials, queries, fragments
or paths. Use a valid DNS name, canonical IPv4 address, or bracketed IPv6 address.
The planner rejects ambiguous numeric hostnames, malformed authorities and
loopback or unspecified addresses. It preserves the accepted origin exactly in
the plan. Reachability and installed endpoint compatibility require separate checks.

`hybrid` and `managed` modes require HTTPS and an explicit provider ID. They
record that provider onboarding is required, but do not create a session or
claim identity, entitlement or payment status. Isolated operation does not
require managed membership. No provider is chosen by default.

Unknown input fields, duplicate JSON keys, invalid hashes and oversized inputs
are rejected. Do not include credentials, serial numbers, backup paths or media
in these contracts. The exported plan is a preparation record, not a recovery
backup or an executable filesystem/sector change plan.

## Next integration stages

The [conversion review bundle](conversion-review-bundle.md) now recomputes the
preparation, recovery, GPT, firewall and endpoint components in one offline call.
It checks their shared references and backup byte relationships and produces a
local review page. Complete conversion and apply remain unavailable.

The [bounded capture adapter](bounded-capture-adapter.md) now connects fixed
read plans to the dedicated native host with component pin checks, deadlines and
terminal receipts. Its integration tests use the compiled USB-stub host. Real
artifact provenance/dependencies, hardware admission and recovery remain gates;
capture receipts do not make this preparation plan executable.

The [offline primary GPT audit](primary-gpt-audit.md) can now inspect retained
prefix evidence without importing device-control code. It checks a bounded
partition-table profile, while native capture, device association, release/
filesystem support and exact-change planning remain separate work.

1. Connect real read-only host/device audit adapters, supported layout evidence
   and immutable recovery verification to this contract.
2. The [offline firewall sector preview](firewall-sector-preview.md) now resolves
   the existing firewall profile in both retained rootfs images and exports exact
   proposed deltas. It covers that component only; full filesystem acceptance,
   endpoint/certificate changes and complete conversion review remain.
   The [endpoint file preview](endpoint-file-preview.md) now produces the
   Jetstream API/Hub component from an explicit target and records outstanding
   TLS requirements. It does not install trust or plan other native/SSM routes.
3. Invoke the proven bounded writer, read back changes and retain rollback
   evidence without widening its write scope.
4. Add nonce-bound provider handoff, remote identity/API/socket/speech checks,
   redacted diagnostics and verified rollback/provider switching.

Keep the robot's installed release, tool computer OS, USB method and selected
hosting OS/CPU in the hardware support matrix. Passing plan/export tests on an
OS does not declare every combination supported.
