# Candidate platform options

The owner has since selected a dedicated Hyper-V Ubuntu guest (option 1 under "Zero-Cost Dedicated
Linux VM Options"). The Docker Desktop and Lima options below are kept as history. Selecting a
platform does not authorize qualification.

This is a recommendation, not a platform approval or qualification result. Full capacity execution requires separate owner authorization after independent review of the exact adapter and generated manifests. A real guest must have an independently limited 4,294,967,296 bytes of assigned RAM and zero effective swap; the worker's separate 1-GiB peak RSS gate, operation/case deadlines, evidence and failure rules still apply. The Mac host's memory and a container limit alone are not evidence of a 4-GiB dedicated VM.

**Proposed first option:** a dedicated local Docker Desktop Linux VM, configured by the owner to exactly 4 GiB VM memory and zero VM swap, with no competing workloads and a fresh isolated worker per case. Docker Desktop is installed and its backend process was observed on the preparation machine; neither its current VM settings nor suitability for a dedicated per-case environment was verified. Treat this as a conditional configuration, not an approved or ready guest. Docker container memory flags alone do not prove the VM assignment or guest swap state. If isolation or repeatable VM lifecycle cannot be demonstrated, reject this option rather than relaxing the gate.

**Alternative:** an isolated local Linux VM under a native-architecture Lima installation, separately configured and evidenced to the same limits, with fresh guest/worker per case. The available `/usr/local/bin/limactl` and `colima` are x86_64 binaries; under the observed translated shell Lima refused to run, and an arm64 launch reported an incompatible binary. No working Lima guest was verified. Installing/replacing tools or creating/starting any guest is outside this preparation; select an already-authorized option or seek approval if resources/spend are required.

## Zero-Cost Dedicated Linux VM Options on Owner's Windows PC (Offline Setup Procedure)

1. **Recommended ($0): Dedicated Windows Hyper-V Quick Create / Ubuntu Server VM (or VirtualBox Ubuntu 24.04 LTS Server)**
   - Allocate **exactly `4096 MiB` fixed RAM** (disable Dynamic Memory in Hyper-V) and **0 swap** at OS partitioning (no swap partition, no `/swapfile`, disable `systemd` swap targets).
   - Give the VM its own isolated disk image and dedicated snapshot before starting E4; shut down competing apps on the Windows host.
   - Inside the Ubuntu guest, install only Python 3.12 + `uv`. Before preparing any checkout, the owner must resolve the candidate SHA reviewed for that run from the approved RC review record and record the full 40-character SHA below as `<REVIEWED_CANDIDATE_SHA>`. Clone the repository, check out that exact SHA, then verify `git rev-parse HEAD` equals the recorded SHA. Do not substitute a branch name, a remembered SHA, or a production pin for this candidate checkout. Sync offline/locked and copy the private generated evidence manifests outside the repo path.
2. **Conditional Alternative ($0): Windows WSL2 (`C:\Users\<USER>\.wslconfig`)**
   - Only acceptable if verified `/proc/meminfo` (`MemTotal`) falls within `[3.5 GiB, 4.0 GiB]` (`3758096384..4294967296` bytes), `/proc/swaps` shows zero entries (`SwapTotal: 0 kB`), and `wsl --shutdown` precedes each case so the VM boots clean without shared Linux processes:
     ```ini
     [wsl2]
     memory=4GB
     swap=0
     processors=4
     ```
   - Note: Hyper-V / VirtualBox dedicated Linux VM provides stronger OS/kernel isolation than WSL2 shared lightweight utility VM; inspect `/proc/meminfo`, `/proc/swaps`, and `/sys/fs/cgroup` inside the guest before signing `authorization.json`.

### Mandatory Pre-Authorization Dry Probe Commands (Run Inside Linux Guest)
```bash
uname -s -m
cat /proc/meminfo | grep -E 'MemTotal|SwapTotal'
cat /proc/swaps
swapon --show
cat /etc/machine-id || hostname
python3 - <<'PY'
import sys; sys.path.insert(0, "scripts")
from capacity_execute import read_guest_facts
import json; print(json.dumps(read_guest_facts(), indent=2))
PY
```
Verify `"supported": true`, `"swap_total_bytes": 0`, `"swap_devices": []`, `"memory_total_bytes"` within `[3758096384, 4294967296]`, and capture `"observed_identifier"` verbatim for `guest.identifier` in E4 `authorization.json`.

Before a separately authorized run, independently record hypervisor/VM identity, actual assigned bytes, guest OS/architecture, CPython patch and pinned lock, guest `/proc/meminfo`, `/proc/swaps`, `swapon --show`, worker and controller isolation, and effective cgroup limits if applicable. Confirm no guest swap and no other workloads. Capture these facts for each fresh case. A missing, inconsistent or insufficient measurement fails the prerequisite. Validate instrumentation and negative controls without running the capacity matrix or terminating processes. Do not change an existing developer VM's settings as part of this document.

The **production pin** (`production_sha` and `src_tree` in the E4 authorization package) identifies the production code under qualification. The **exact harness/candidate checkout SHA** is a separate value: resolve it from the candidate explicitly reviewed for the run, record it as `<REVIEWED_CANDIDATE_SHA>`, and verify the checkout with `git rev-parse HEAD` before preparing the harness. Neither value replaces the other. These preparation instructions do not authorize E4 qualification; execution still requires the separate owner authorization described in the E4 package.
