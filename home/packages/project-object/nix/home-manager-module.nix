{ config, lib, pkgs, ... }:

let
  cfg = config.programs.project-object;
  package = cfg.package;
  # Reuse the pinned native Backlog UI/parser; add only guarded connected routes/page.
  connectedBacklog = cfg.backlog.package.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      ${pkgs.python3}/bin/python ${../../project-backlog/native}/patch.py .
    '';
    installCheckPhase = (old.installCheckPhase or "") + ''
      bun test src/connected/model.test.ts
      bun --check
    '';
  });
  backlogLauncher = pkgs.callPackage ../../project-backlog {
    backlog = connectedBacklog;
    inherit (cfg.backlog) scopes projects newProjects defaultPorts;
  };
  backlogServices = lib.listToAttrs (lib.concatMap (scope:
    let
      key = if scope.streamId == null then scope.projectId else scope.streamId;
    in [
      {
        name = "project-backlog-${key}";
        value = {
          Unit = { Description = "Private scope Backlog.md server"; PartOf = [ "graphical-session.target" ]; };
          Service = {
            ExecStart = "${backlogLauncher}/bin/project-backlog serve --scope ${key}";
            Restart = "on-failure";
            RestartSec = 3;
            UMask = "0077";
          };
        };
      }
      {
        name = "project-backlog-viewer-${key}";
        value = {
          Unit = { Description = "Open the scoped Backlog.md viewer"; PartOf = [ "graphical-session.target" ]; };
          Service = {
            Type = "oneshot";
            ExecStart = "${backlogLauncher}/bin/project-backlog show --scope ${key}";
            Environment = "PATH=${lib.makeBinPath [ package pkgs.hyprland pkgs.systemd ]}:/etc/profiles/per-user/${config.home.username}/bin";
            TimeoutStartSec = 70;
            UMask = "0077";
          };
        };
      }
    ]) cfg.backlog.scopes);
  # Registry-marked projects can exist even after disabling the creation default.
  backlogTemplates = {
    "project-backlog@" = {
      Unit = { Description = "Private scope Backlog.md server %i"; PartOf = [ "graphical-session.target" ]; };
      Service = {
        ExecStart = "${backlogLauncher}/bin/project-backlog serve --scope %i";
        Restart = "on-failure";
        RestartSec = 3;
        UMask = "0077";
      };
    };
    "project-backlog-viewer@" = {
      Unit = { Description = "Open scoped Backlog.md viewer %i"; PartOf = [ "graphical-session.target" ]; };
      Service = {
        Type = "oneshot";
        ExecStart = "${backlogLauncher}/bin/project-backlog show --scope %i";
        Environment = "PATH=${lib.makeBinPath [ package pkgs.hyprland pkgs.systemd ]}:/etc/profiles/per-user/${config.home.username}/bin";
        TimeoutStartSec = 70;
        UMask = "0077";
      };
    };
  };
in
{
  options.programs.project-object = {
    enable = lib.mkEnableOption "the system-wide project picker";
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ../. {
        backlogLauncher = if cfg.backlog.enable then backlogLauncher else null;
      };
      description = "Project Object package to install.";
    };
    backlog = {
      enable = lib.mkEnableOption "private scope-local Backlog.md records";
      package = lib.mkOption { type = lib.types.package; description = "Pinned Backlog.md package."; };
      newProjects = lib.mkEnableOption "initialize PM records for newly created projects and inherit them in their streams (existing projects unchanged)";
      defaultPorts = lib.mkOption {
        default = [ 16600 19999 ];
        type = lib.types.addCheck (lib.types.listOf lib.types.port) (v: builtins.length v == 2 && builtins.elemAt v 0 <= builtins.elemAt v 1);
        description = "Shared stable loopback port pool for registry-marked projects; allocated lazily on explicit viewer use, never during creation.";
      };
      projects = lib.mkOption {
        default = [ ];
        description = "Opt in a parent and all its current/future streams, with separate stores and a reserved loopback port range.";
        type = lib.types.listOf (lib.types.submodule {
          options = {
            projectId = lib.mkOption { type = lib.types.strMatching "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"; };
            ports = lib.mkOption {
              type = lib.types.addCheck (lib.types.listOf lib.types.port) (v: builtins.length v == 2 && builtins.elemAt v 0 <= builtins.elemAt v 1);
              description = "Inclusive reserved range; ports are assigned once under a private lock and retained across restarts.";
            };
          };
        });
      };
      scopes = lib.mkOption {
        default = [ ];
        description = "Opt-in project/stream stores. No existing TODO files are migrated.";
        type = lib.types.listOf (lib.types.submodule {
          options = {
            projectId = lib.mkOption { type = lib.types.strMatching "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"; };
            streamId = lib.mkOption { type = lib.types.nullOr (lib.types.strMatching "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"); default = null; };
            port = lib.mkOption { type = lib.types.port; };
          };
        });
      };
    };
    enableHyprlandBinding = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Add Super+P and use the project-aware terminal in Hyprland.";
    };
    installPiExtension = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Install the Project Object Pi extension.";
    };
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ package ] ++ lib.optionals cfg.backlog.enable [ backlogLauncher connectedBacklog ];
    systemd.user.services = lib.mkIf cfg.backlog.enable (backlogServices // backlogTemplates);
    assertions = lib.optionals cfg.backlog.enable [
      {
        assertion = lib.all (p: builtins.elemAt p.ports 1 < builtins.elemAt cfg.backlog.defaultPorts 0 || builtins.elemAt p.ports 0 > builtins.elemAt cfg.backlog.defaultPorts 1) cfg.backlog.projects
          && lib.all (s: s.port < builtins.elemAt cfg.backlog.defaultPorts 0 || s.port > builtins.elemAt cfg.backlog.defaultPorts 1) cfg.backlog.scopes;
        message = "The shared default Backlog port pool must not overlap explicit scopes or project ranges.";
      }
      {
        assertion = builtins.length cfg.backlog.projects == builtins.length (lib.unique (map (p: p.projectId) cfg.backlog.projects));
        message = "Backlog project policies must be unique.";
      }
      {
        assertion = lib.all (p: lib.all (q: p == q || builtins.elemAt p.ports 1 < builtins.elemAt q.ports 0 || builtins.elemAt q.ports 1 < builtins.elemAt p.ports 0) cfg.backlog.projects) cfg.backlog.projects
          && lib.all (s: lib.all (p: s.port < builtins.elemAt p.ports 0 || s.port > builtins.elemAt p.ports 1) cfg.backlog.projects) cfg.backlog.scopes;
        message = "Backlog project ranges and explicit scope ports must not overlap.";
      }
      {
        assertion = builtins.length cfg.backlog.scopes == builtins.length (lib.unique (map (s: s.port) cfg.backlog.scopes));
        message = "Backlog scopes must have distinct loopback ports.";
      }
      {
        assertion = builtins.length cfg.backlog.scopes == builtins.length (lib.unique (map (s: if s.streamId == null then s.projectId else s.streamId) cfg.backlog.scopes));
        message = "Backlog scopes must have distinct UUIDs.";
      }
    ];

    xdg.configFile."vivaldi/NativeMessagingHosts/org.project_object.browser.json".text = builtins.toJSON {
      name = "org.project_object.browser";
      description = "Private Project Object native-session bridge";
      path = "${package}/bin/project-browser-host";
      type = "stdio";
      allowed_origins = [ "chrome-extension://gkagbidkbfggbfholmeainnbjjbcapfo/" ];
    };

    xdg.configFile."pi/agent/extensions/project-object.ts" = lib.mkIf cfg.installPiExtension {
      source = "${package}/share/project-object/pi/project-object.ts";
    };
    xdg.configFile."project-object/init" = lib.mkIf cfg.installPiExtension {
      source = "${package}/share/project-object/pi/skills/init";
      recursive = true;
    };
    xdg.desktopEntries.project-browser = {
      name = "Project Browser";
      comment = "Open web links in the active Project Object context";
      exec = "${package}/bin/project-browser open --mode adjacent %U";
      icon = "vivaldi";
      terminal = false;
      type = "Application";
      mimeType = [ "x-scheme-handler/http" "x-scheme-handler/https" ];
      noDisplay = true;
    };

    # A compact navigation label, independent of ordinary notification styling.
    services.mako.settings."app-name=\"Project Workspace\"" = {
      anchor = "top-center";
      layer = "overlay";
      format = "%s";
      markup = false;
      icons = false;
      history = false;
      "text-alignment" = "center";
      font = "sans-serif 16";
      width = 640;
      height = 80;
      padding = "14,24";
      margin = "48,12";
      "border-radius" = 12;
      "background-color" = "#181825ee";
      "border-color" = "#45475aff";
      "default-timeout" = 1500;
      "ignore-timeout" = true;
    };

    # Visibility is owned by the central notification registry, including the
    # navigation-feedback exception in DND. This module owns presentation only.

    wayland.windowManager.hyprland.settings = lib.mkIf cfg.enableHyprlandBinding (if config.wayland.windowManager.hyprland.configType == "lua" then {
      terminal._var = lib.mkForce "${package}/bin/project-terminal";
      bind = lib.mkAfter (map (entry: {
        _args = [ (builtins.elemAt entry 0)
          (lib.generators.mkLuaInline "hl.dsp.exec_cmd(${lib.generators.toLua { } (builtins.elemAt entry 1)})") ];
      }) [
        [ "SUPER + P" "${package}/bin/project-picker" ]
        [ "SUPER + X" "${package}/bin/project-picker --close-active-workspace" ]
        [ "SUPER + n" "${package}/bin/project-picker --next-attention" ]
        [ "SUPER + SHIFT + n" "${package}/bin/project-picker --previous-attention" ]
      ]);
      on = lib.mkAfter [{ _args = [ "hyprland.start" (lib.generators.mkLuaInline ''function()
        hl.exec_cmd(${lib.generators.toLua { } "${package}/bin/project-picker --preload"})
      end'') ]; }];
      window_rule = lib.mkAfter (map (effects: {
        match.class = "^(dev.project_object.Picker|project-picker)$";
      } // effects) [ { float = true; } { center = true; } { size = "760 570"; } ]);
    } else {
      "$terminal" = lib.mkForce "${package}/bin/project-terminal";
      bind = lib.mkAfter [
        "$mod, P, exec, ${package}/bin/project-picker"
        "$mod, X, exec, ${package}/bin/project-picker --close-active-workspace"
        "$mod, n, exec, ${package}/bin/project-picker --next-attention"
        "$mod SHIFT, n, exec, ${package}/bin/project-picker --previous-attention"
      ];
      exec-once = lib.mkAfter [ "${package}/bin/project-picker --preload" ];
      windowrule = lib.mkAfter [
        "match:class ^(dev.project_object.Picker|project-picker)$, float on"
        "match:class ^(dev.project_object.Picker|project-picker)$, center on"
        "match:class ^(dev.project_object.Picker|project-picker)$, size 760 570"
      ];
    });
  };
}
