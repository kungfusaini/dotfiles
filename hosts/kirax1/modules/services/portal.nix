{ config, pkgs, ... }:

let
  mountpoint = "/mnt/portal";
  # Do not inherit root's SSH config, agent, proxy commands or extra identities.
  ssh = pkgs.writeShellScript "portal-ssh" ''
    exec ${pkgs.openssh}/bin/ssh -F /dev/null "$@"
  '';
in
{
  boot.supportedFilesystems = [ "fuse.sshfs" ];

  sops.secrets.portal-laptop-ssh-key = {
    sopsFile = ../../../../sops/portal.json;
    format = "json";
    key = "laptop-ssh-key";
    owner = "root";
    mode = "0400";
  };

  # Independently checked against Hetzner's published ED25519 fingerprint:
  # SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM
  environment.etc."portal/known_hosts".text = ''
    [u733744-sub1.your-storagebox.de]:23 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIICf9svRenC/PLKIL9nk6K/pxQgoiFC41wTNvoIncOxs
  '';

  systemd.mounts = [
    {
      description = "Private Storage Box Portal (SFTP)";
      where = mountpoint;
      what = "u733744-sub1@u733744-sub1.your-storagebox.de:/home/files";
      type = "fuse.sshfs";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];
      # Permit the next access to retry after a failed mount.
      unitConfig.StartLimitIntervalSec = 0;
      mountConfig = {
        DirectoryMode = "0555";
        TimeoutSec = "25s";
      };
      options = builtins.concatStringsSep "," [
        "_netdev"
        "nodev"
        "nosuid"
        "noexec"
        "allow_other"
        "default_permissions"
        # NixOS assigns this user's existing UID dynamically (the option is null).
        "uid=1000"
        "gid=${toString config.users.groups.users.gid}"
        "umask=0077"
        "sshfs_sync"
        "direct_io"
        "dir_cache=no"
        "attr_timeout=1"
        "entry_timeout=1"
        "negative_timeout=0"
        "contain_symlinks"
        # Exit/unmount on disconnect rather than queue operations indefinitely.
        # The automount reconnects on the next access; failed writes need retrying.
        "auto_unmount"
        "ssh_command=${ssh}"
        "port=23"
        "BatchMode=yes"
        "IdentityAgent=none"
        "IdentitiesOnly=yes"
        "IdentityFile=${config.sops.secrets.portal-laptop-ssh-key.path}"
        "UserKnownHostsFile=/etc/portal/known_hosts"
        "GlobalKnownHostsFile=/dev/null"
        "StrictHostKeyChecking=yes"
        "UpdateHostKeys=no"
        "PasswordAuthentication=no"
        "KbdInteractiveAuthentication=no"
        "ConnectTimeout=10"
        "ConnectionAttempts=1"
        "ServerAliveInterval=5"
        "ServerAliveCountMax=2"
      ];
    }
  ];

  systemd.automounts = [
    {
      description = "Connect the private Portal on access";
      where = mountpoint;
      wantedBy = [ "multi-user.target" ];
      automountConfig = {
        DirectoryMode = "0555";
        TimeoutIdleSec = "5min";
      };
    }
  ];
}
