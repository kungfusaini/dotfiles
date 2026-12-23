# Private Portal (kirax1 and Android)

Owning record: **Storage TASK-27**, in the Machine / Storage scoped Backlog.

## Use

`~/portal` is the shared online folder. Use `yazi ~/portal`, `cp`, or normal file
operations from an agent. It resolves to the root-managed `/mnt/portal` SFTP
mount, backed by `chest-1:portal/files` on the existing 1 TiB Storage Box.
Access connects automatically; the mount can disconnect after five idle minutes.
The laptop need not be on for the phone to connect.

This is **not offline sync or an independent backup**. Deleting a file from one
device removes the shared file. Keep originals until an upload has completed.
Do not put databases, live Git working trees or application environments here.
Avoid editing the same file simultaneously on both devices. A failed/interrupted
write must be retried and its destination checked; it is not queued for later.

## Android connection

Install [Material Files](https://github.com/zhanghai/MaterialFiles) from its linked
Play Store/F-Droid listing. Add **SFTP server**, not FTP, SMB or WebDAV:

- Name: Portal
- Host: `u733744-sub2.your-storagebox.de`
- Port: `23`
- Username: `u733744-sub2`
- Password: obtain through the private credential handoff, never chat or Git
- Directory: `/home/files`
- Server ED25519 fingerprint: `SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM`

Compare the full fingerprint before accepting a first connection. Stop if it
changes unexpectedly. Save the connection and use it to copy/upload files;
Android app/share-sheet behavior must be confirmed on the actual phone.

## Security and limits

- SFTP encrypts connections. Files on the Storage Box are deliberately not
  client-side encrypted, per the user's requirement. Hetzner and the main account
  retain access; this is not zero-knowledge storage.
- Two strong, unique account passwords are encrypted in `sops/portal.json`.
  Laptop access uses its dedicated SSH key, decrypted root-only to
  `/run/secrets/portal-laptop-ssh-key`. The key never enters the Nix store in
  plaintext. Android receives only its own password.
- The laptop and Android subaccounts are restricted to the **same** `portal`
  directory. Existing `archives`, photos and gaming backups are outside it.
  Their shared `.ssh/authorized_keys` contains only the Portal laptop public key;
  filesystem contents are shared, not isolated between these trusted devices.
- Laptop SSH ignores user config and agents, uses only the Portal key, and pins
  the independently verified Hetzner host key. It never accepts new keys silently.
- WebDAV and SMB remain disabled for these accounts. Hetzner **always permits
  FTP/FTPS and password authentication**; it cannot enforce SFTP-only or a device
  allowlist. Use SFTP exclusively, protect saved credentials and revoke a lost
  device's access promptly. Strong credentials do not protect a compromised phone
  or laptop. Same-user agents can read Portal contents by design.
- Only sumeet (and root) can access the mounted files locally. The mount uses
  `nodev,nosuid,noexec`, default permission checks, a restrictive umask, and
  contained symlinks. These are safeguards, **not a sandbox for hostile files**.
- No disk-backed write cache or offline queue. Writes are synchronous; directory
  caching is disabled to make phone changes visible promptly. On transport loss,
  SSHFS exits and auto-unmounts instead of reconnecting forever. Next access
  triggers a fresh connection. Connection attempts and mount startup have timeouts;
  network I/O is not instant and applications must handle errors.
- The underlying mountpoint is root-owned, mode 0555, beneath root-owned `/mnt`.
  If mounting fails, normal user writes cannot silently land in a local fallback
  directory. No global FUSE `user_allow_other` setting is needed for this root mount.

## Recovery and revocation

Retain the existing SOPS age identity outside this laptop through the established
secret-recovery process. Losing both the encrypted credentials and their recovery
access would require resetting credentials through Hetzner. Do not paste private
keys, the age identity or passwords into issues, worklogs, terminal recordings or
Git. The encrypted SOPS file is safe to version; plaintext exports are not.

For a lost phone, reset the **Android subaccount password** using the scoped
Hetzner API/Console; do not delete the shared Portal directory. For a lost laptop,
remove its public key from `portal/.ssh/authorized_keys` **and** reset the laptop
subaccount password, then provision a replacement key. Because both accounts share
one directory, the laptop key is accepted under either username until removed.
Rotating only the laptop password does not revoke its SSH key. After a laptop
key rotation update encrypted SOPS source, validate/deploy, then remount safely.
All credential rotation and cloud changes require explicit approval.

Inspect with `systemctl status mnt-portal.automount mnt-portal.mount` and
`findmnt --mountpoint /mnt/portal`. Unavailable access should fail, not become an
offline folder. Any repair must preserve remote files and avoid lazy unmounts
while writes are active.

## Verification

`tests/portal.nix` asserts the evaluated security/automount configuration.
`python3 tests/portal_live.py` tests the deployed path using fresh disposable test
files, including permissions and symlink containment. Private provisioning
receipts and a real cross-account SFTP/SSHFS probe (including interrupted
transport, backing-directory write refusal, and host-key mismatch rejection)
are under `~/.cache/portal-setup-20261223`; no credentials are in those receipts.
Actual phone operation is a separate manual acceptance step.

## Primary references

- [Hetzner Storage Box access, subaccount scope, host keys and limitations](https://docs.hetzner.com/storage/storage-box/general/)
- [SSHFS mount behavior](https://man.archlinux.org/man/sshfs.1)
- [Material Files](https://github.com/zhanghai/MaterialFiles)
