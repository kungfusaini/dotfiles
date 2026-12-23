# nix eval --json --expr 'let f = builtins.getFlake "git+file:///home/sumeet/.config/nixos?rev=REV"; in import (f.outPath + "/tests/portal.nix") { config = f.nixosConfigurations.kirax1.config; }'
{ config }:
let
  mount = builtins.head (builtins.filter (unit: unit.where == "/mnt/portal") config.systemd.mounts);
  automount = builtins.head (builtins.filter (unit: unit.where == "/mnt/portal") config.systemd.automounts);
  options = builtins.filter builtins.isString (builtins.split "," mount.options);
  includes = value: builtins.elem value options;
  secret = config.sops.secrets.portal-laptop-ssh-key;
in
assert mount.type == "fuse.sshfs";
assert mount.what == "u733744-sub1@u733744-sub1.your-storagebox.de:/home/files";
assert mount.mountConfig.DirectoryMode == "0555";
assert mount.mountConfig.TimeoutSec == "25s";
assert mount.unitConfig.StartLimitIntervalSec == 0;
assert automount.automountConfig.DirectoryMode == "0555";
assert automount.automountConfig.TimeoutIdleSec == "5min";
assert automount.wantedBy == [ "multi-user.target" ];
assert builtins.all includes [
  "_netdev" "nodev" "nosuid" "noexec" "allow_other" "default_permissions"
  "uid=1000" "gid=100" "umask=0077" "auto_unmount" "sshfs_sync" "direct_io"
  "dir_cache=no" "contain_symlinks" "BatchMode=yes" "IdentityAgent=none"
  "IdentitiesOnly=yes" "StrictHostKeyChecking=yes" "UpdateHostKeys=no"
  "UserKnownHostsFile=/etc/portal/known_hosts" "GlobalKnownHostsFile=/dev/null"
  "PasswordAuthentication=no" "KbdInteractiveAuthentication=no"
  "IdentityFile=/run/secrets/portal-laptop-ssh-key" "ConnectTimeout=10"
  "ConnectionAttempts=1" "ServerAliveInterval=5" "ServerAliveCountMax=2"
];
assert !includes "reconnect";
assert !includes "delay_connect";
assert secret.owner == "root";
assert secret.mode == "0400";
assert secret.key == "laptop-ssh-key";
assert secret.format == "json";
assert config.home-manager.users.sumeet.home.file."portal".enable;
{
  inherit (mount) where what type options;
  secretPath = secret.path;
  backingDirectoryMode = automount.automountConfig.DirectoryMode;
}
