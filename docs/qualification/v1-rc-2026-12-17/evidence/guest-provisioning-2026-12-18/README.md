# Guest provisioning evidence — 2026-12-18

Read-only checks of the artifacts prepared on the Windows host for the
dedicated E4/E5 guest `et-e4-qual-01`, before the owner creates the VM. Nothing
here created, started or changed a VM, and no qualification was run. The
private SSH key on the host was not read or copied. Only its public half
appears here.

| File | Check | Result |
|---|---|---|
| `01-artifact-digests.txt` | sha256 and size of every prepared file | cloud image `8b30889c…8757`; converted VHDX `e4a69626…7a21`; seed `76c03d12…029c`; script digests listed |
| `02-ubuntu-image-signature.txt` | `gpg --verify` of Ubuntu's `SHA256SUMS` with key `D2EB 4462 6FDD C30B 513D 5BB7 1A5D 6C4C 7DB8 7C81` (UEC Image Automatic Signing Key), fetched over HTTPS into a new empty keyring | `GOODSIG`/`VALIDSIG` (signature made 2026-12-15); its `noble-server-cloudimg-amd64.img` entry equals the image's sha256 |
| `ubuntu-noble-SHA256SUMS`, `ubuntu-noble-SHA256SUMS.gpg` | Ubuntu's published checksum list and detached signature, as used above | for re-verification: `gpg --verify ubuntu-noble-SHA256SUMS.gpg ubuntu-noble-SHA256SUMS` |
| `03-seed-content-check.txt` | strings present in the NoCloud seed | volume label `CIDATA`; user `etqual` with a locked password, SSH key login only, root login disabled; the public key below; swap removal and `swap.target` masked; unattended upgrades disabled; `auditd` installed; no private key material |
| `04-hyperv-services.txt` | Hyper-V services and module, read without elevation | `vmms`, `vmcompute`, `hvhost` running; `Get-VM` needs elevation |
| `et_guest_ed25519.pub` | the only key authorized for `etqual` | public key only |
| `SHA256SUMS` | sha256 of every file above | `sha256sum -c SHA256SUMS` |

**Provenance limits.** The cloud image is bound to Ubuntu's signature. The
VHDX was converted from that image with `qemu-img` (resized to 64 GiB virtual,
dynamic VHDX). VHDX files carry generated identifiers, so the VHDX digest
identifies this particular converted file and cannot be reproduced
byte-for-byte from the image. A reviewer who wants to confirm the content can
compare the two images with `qemu-img compare`, which checks disk contents
rather than file bytes. The seed was checked by content strings; it was not
rebuilt here.
