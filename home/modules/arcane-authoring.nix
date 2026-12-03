{ config, pkgs, ... }:
let
  authoring = pkgs.callPackage ../packages/arcane-authoring {
    projectObject = config.programs.project-object.package;
    dolphin = pkgs.kdePackages.dolphin;
  };
in {
  home.packages = [ authoring ];
  systemd.user.services."arcane-authoring-preview@" = {
    Unit = {
      Description = "Private live Codex authoring preview for stream %i";
      PartOf = [ "graphical-session.target" ];
    };
    Service = {
      Type = "simple";
      ExecStart = "${authoring}/bin/arcane-authoring --serve %i";
      UMask = "0077";
      TimeoutStopSec = 20;
      KillMode = "control-group";
      # Development-only: the selected stream checkout is deliberately read at
      # runtime so saved component edits hot-reload. The launcher is immutable.
      Environment = [ "NEXT_TELEMETRY_DISABLED=1" ];
    };
  };
}
