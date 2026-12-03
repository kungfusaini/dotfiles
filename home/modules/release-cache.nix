{ config, pkgs, ... }:

let
  releaseCache = pkgs.callPackage ../packages/release-cache { };
in
{
  home.packages = [ releaseCache ];
  systemd.user.services.release-cache-retention = {
    Unit.Description = "Trim explicitly completed disposable release caches, preserving active/failed builds";
    Service = {
      Type = "oneshot";
      ExecStart = "${releaseCache}/bin/release-cache sweep --apply";
      Environment = [
        "XDG_CACHE_HOME=${config.xdg.cacheHome}"
        "XDG_DATA_HOME=${config.xdg.dataHome}"
      ];
      UMask = "0077";
      Nice = 15;
      IOSchedulingClass = "idle";
      TimeoutStartSec = "30min";
      MemoryMax = "512M";
      NoNewPrivileges = true;
      PrivateTmp = true;
      ProtectSystem = "strict";
      ProtectHome = "read-only";
      ReadWritePaths = [
        "-${config.xdg.cacheHome}/arcane-codex/public-release"
        "-${config.xdg.dataHome}/project-object/projects/71717bd1-0e66-4fb6-8757-12042fcb2a2a/streams"
      ];
      RestrictAddressFamilies = [ "AF_UNIX" ];
    };
  };
  systemd.user.timers.release-cache-retention = {
    Unit.Description = "Check completed release scratch caches every fifteen minutes";
    Timer = {
      OnStartupSec = "5min";
      OnUnitInactiveSec = "15min";
      AccuracySec = "1min";
      WakeSystem = false;
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
