{ config, lib, pkgs, ... }:

let
  loupeIndependent = pkgs.callPackage ./packages/loupe.nix { };
  cli-microsoft365 = pkgs.buildNpmPackage {
    pname = "cli-microsoft365";
    version = "11.11.0";

    src = pkgs.fetchurl {
      url = "https://registry.npmjs.org/@pnp/cli-microsoft365/-/cli-microsoft365-11.11.0.tgz";
      hash = "sha256-RdtTd3szeKVXSqNqLRRMuHKsyoPFYJt4q1mBBR59LRc=";
    };

    postPatch = ''
      rm npm-shrinkwrap.json
      cp ${../packages/cli-microsoft365-package-lock.json} package-lock.json
    '';

    npmDepsHash = "sha256-FUwuRUpd/rH8Ut4VFrNTihwvDjQxHMbBRT2mqT5bbk8=";
    dontNpmBuild = true;
  };
in
{
  imports = [
    ./modules/kontakt.nix
    ./modules/codex-usage.nix
    ./modules/command-center-roundup.nix
    ./modules/release-cache.nix
    ./modules/agent-techniques-weekly.nix
    ./modules/life-atlas-audio.nix
    ./modules/laptop-instrument.nix
    ./modules/display.nix
    ./modules/hypr.nix
    ./modules/kitty.nix
    ./modules/mako.nix
    ./modules/mewtion.nix
    ./modules/microphone.nix
    ./modules/pegasus.nix
    ./modules/pi.nix
    ./packages/project-object/nix/home-manager-module.nix
    ./modules/power-status.nix
    ./modules/portal.nix
    ./modules/agent-lid-sleep.nix
    ./modules/tablet-workspace.nix
    ./modules/vim.nix
    ./modules/arcane-authoring.nix
    ./modules/voxtype.nix
    ./modules/waybar.nix
    ./modules/yazi.nix
    ./modules/zotero.nix
  ];

  home.username = "sumeet";
  home.homeDirectory = "/home/sumeet";

  # Match the NixOS release used by the host. Do not change casually.
  home.stateVersion = "26.05";

  xdg = {
    enable = true;
    userDirs = {
      enable = true;
      createDirectories = true;
      projects = "${config.home.homeDirectory}/matrix/projects";
    };
    mimeApps = {
      enable = true;
      defaultApplications = {
        # Loupe supports pinch zoom on both touchpads and touchscreens.
        "image/avif" = "org.gnome.Loupe.desktop";
        "image/bmp" = "org.gnome.Loupe.desktop";
        "image/gif" = "org.gnome.Loupe.desktop";
        "image/heic" = "org.gnome.Loupe.desktop";
        "image/heif" = "org.gnome.Loupe.desktop";
        "image/jpeg" = "org.gnome.Loupe.desktop";
        "image/jxl" = "org.gnome.Loupe.desktop";
        "image/png" = "org.gnome.Loupe.desktop";
        "image/svg+xml" = "org.gnome.Loupe.desktop";
        "image/tiff" = "org.gnome.Loupe.desktop";
        "image/webp" = "org.gnome.Loupe.desktop";
        "x-scheme-handler/mailto" = "thunderbird.desktop";
        "x-scheme-handler/mid" = "thunderbird.desktop";
        "message/rfc822" = "thunderbird.desktop";
        "text/calendar" = "thunderbird.desktop";
        "application/x-extension-ics" = "thunderbird.desktop";
        "text/html" = "vivaldi-stable.desktop";
        "x-scheme-handler/http" = "project-browser.desktop";
        "x-scheme-handler/https" = "project-browser.desktop";
      };
    };
  };

  # User-session tools used by Home Manager managed scripts/keybindings.
  home.packages = with pkgs; [
    brightnessctl
    cli-microsoft365
    loupeIndependent
    nicotine-plus
    nodejs
    poppler-utils
    xarchiver
    (callPackage ./packages/stremio.nix { })
    (callPackage ./packages/private-x11 { })
  ];

  xdg.configFile."ardour9/templates/Musical Sketch/Musical Sketch.template".source =
    ./config/ardour/musical-sketch.template;

  # Ardour writes this file itself; update only scaling rather than managing a
  # read-only ui_config symlink. Never race a running instance's preferences.
  home.activation.ardourScale = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    if ${pkgs.procps}/bin/pgrep -u "$UID" -x ArdourGUI >/dev/null; then
      echo "Ardour is running; skipping its 125% UI scale preference."
    else
      run ${pkgs.python3}/bin/python3 ${./scripts/ardour-scale.py} \
        "${config.xdg.configHome}/ardour9/ui_config"
      run ${pkgs.python3}/bin/python3 ${./scripts/ardour-sketch.py} \
        "${config.xdg.configHome}/ardour9" \
        "${config.home.homeDirectory}/Music/ardour" \
        ${./config/ardour/musical-sketch.template}
    fi
  '';

  # Prune stale user and Home Manager generations alongside the system policy.
  nix.gc = {
    automatic = true;
    dates = "weekly";
    options = "--delete-older-than 14d";
  };

  # Accepted native tablet Home/switcher owns folding and tablet entry.
  programs.tablet-native.automatic = true;

  programs.home-manager.enable = true;
  programs.project-object = {
    enable = true;
    backlog = {
      enable = true;
      # New projects get PM records at creation; existing projects retain their policy.
      newProjects = true;
      defaultPorts = [ 16600 19999 ];
      # Approved working-record cutover: prepared projects inherit PM in future streams.
      # Elijah remains deferred while its live records are reconciled.
      projects = [{
        projectId = "acc64f77-cf2f-4b4f-ac51-73bd72407347";
        ports = [ 16421 16520 ];
      } {
        # Project Midguard
        projectId = "77f5e722-c1a6-4016-966d-b1c8f0824d33";
        ports = [ 22000 22099 ];
      } {
        # Reliq
        projectId = "ac5fbc20-b262-446a-9bf8-600a349d751e";
        ports = [ 22100 22199 ];
      } {
        # Personal Website
        projectId = "fd74829a-b584-46df-9815-ff77adbcf12b";
        ports = [ 22200 22299 ];
      } {
        # Machine
        projectId = "3cdd2a27-be51-451c-bfa1-0e181e942198";
        ports = [ 22300 22399 ];
      } {
        # Life Atlas
        projectId = "e4485711-9787-4271-b7b7-11eebe72997c";
        ports = [ 22400 22499 ];
      } {
        # Personal Admin
        projectId = "92f1c3ae-c2b1-40cd-8b20-3118ed1746b7";
        ports = [ 22500 22599 ];
      } {
        # Noema
        projectId = "3d050b93-da3d-4247-a4ba-f9f3ec0eaf46";
        ports = [ 22600 22699 ];
      } {
        # Venture Workspace
        projectId = "f7051f30-9898-4d22-b27e-cb3987e33fbb";
        ports = [ 22700 22799 ];
      } {
        # Corda
        projectId = "9e10003f-0e92-458d-b197-0ae0716ab56d";
        ports = [ 22800 22899 ];
      } {
        # Arcane Codex (reconciled after its active writers settled)
        projectId = "8e1b4cba-4b71-4b0c-902b-9ea9ea57bbc3";
        ports = [ 22900 22999 ];
      }];
      # Keep the established Agents viewer's URL and service identity.
      scopes = [{
        projectId = "acc64f77-cf2f-4b4f-ac51-73bd72407347";
        streamId = "b5c4f742-e090-438c-8110-2af5bf59f1de";
        port = 16420;
      } {
        # Elijah: opt in Logging & Observability only, not sibling streams.
        projectId = "71717bd1-0e66-4fb6-8757-12042fcb2a2a";
        streamId = "ac70918f-7624-4484-99ec-88c34f9aaeee";
        port = 16521;
      } {
        # Elijah: Model Gateway document follow-up only; preserve legacy records.
        projectId = "71717bd1-0e66-4fb6-8757-12042fcb2a2a";
        streamId = "514734ac-971f-4bca-a1ca-dab1b01da194";
        port = 16522;
      } {
        # Elijah: Software Factory workflow spec only; preserve legacy records.
        projectId = "71717bd1-0e66-4fb6-8757-12042fcb2a2a";
        streamId = "5c61623c-40cc-4b9b-9bf3-63ac0f657971";
        port = 16523;
      } {
        # Elijah: CI/CD specification and tasks only; preserve legacy records.
        projectId = "71717bd1-0e66-4fb6-8757-12042fcb2a2a";
        streamId = "dfed840b-bf59-4124-9b6a-5a2688a93052";
        port = 16524;
      }];
    };
  };
}
