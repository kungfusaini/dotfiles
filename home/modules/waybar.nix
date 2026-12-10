{ config, osConfig, micStatusWaybar, pkgs, platformProfileWaybar, ... }:

let
  compactFont = pkgs.callPackage ../packages/cava-compact-font { };
  chatAttention = pkgs.callPackage ../packages/chat-attention {
    hyprland = osConfig.programs.hyprland.package;
  };
  chatWaybarExec = pkgs.writeShellScript "chat-attention-waybar" ''
    # Bound connection setup as well as individual queries. Never leave an old
    # positive badge painted just because the session bus stopped responding.
    if ! ${pkgs.coreutils}/bin/timeout 3 ${chatAttention}/bin/chat-attention-prototype --waybar; then
      printf '%s\n' '{"text":"?","tooltip":"Chat attention unavailable","class":"unknown"}'
    fi
  '';
  audioOutputPicker = pkgs.writeShellApplication {
    name = "audio-output-picker";
    runtimeInputs = with pkgs; [ python3 pulseaudio wofi libnotify ];
    text = ''
      exec python3 ${../scripts/desktop/audio-output-picker.py} "$@"
    '';
  };
  notificationMode = pkgs.writeShellApplication {
    name = "dnd-waybar";
    runtimeInputs = with pkgs; [ mako gnugrep procps util-linux ];
    text = builtins.readFile ../../hosts/kirax1/scripts/desktop/dnd-waybar;
  };
  baseWaybarConfig = builtins.fromJSON (builtins.readFile ../config/waybar/config);
  waybarConfig = baseWaybarConfig // {
    "modules-right" = [ "custom/working-agents" ] ++ (map
      (module: if module == "tray" then "custom/chat-attention" else module)
      baseWaybarConfig."modules-right");
    "custom/chat-attention" = {
      exec = "${chatWaybarExec}";
      return-type = "json";
      format = " {}";
      interval = 3;
      tooltip = true;
      exec-on-event = false;
      on-click = ''${osConfig.programs.hyprland.package}/bin/hyprctl eval 'hl.dsp.focus({workspace="name:comms"})' '';
    };
    "custom/working-agents" = {
      exec = "${config.programs.project-object.package}/bin/project-picker-tui --working-agents-waybar";
      return-type = "json";
      interval = 1;
      tooltip = true;
      on-click = "${config.programs.project-object.package}/bin/project-picker";
    };
    cava = baseWaybarConfig.cava // {
      cava_config = "${../config/waybar/cava.conf}";
    };
    pulseaudio = baseWaybarConfig.pulseaudio // {
      on-click = "${audioOutputPicker}/bin/audio-output-picker";
      tooltip-format = "{desc}\nClick to choose an audio output";
    };
    "custom/dnd" = baseWaybarConfig."custom/dnd" // {
      exec = "${notificationMode}/bin/dnd-waybar";
      on-click = "${notificationMode}/bin/dnd-waybar toggle";
    };
    "custom/mic-status" = baseWaybarConfig."custom/mic-status" // {
      exec = "${micStatusWaybar}/bin/mic-status-waybar";
    };
    "custom/platform-profile" = baseWaybarConfig."custom/platform-profile" // {
      exec = "${platformProfileWaybar}/bin/platform-profile-waybar";
    };
  };

  # Mirror the platform-profile design: subscribe to state-change events in a
  # background service, then signal a short-lived Waybar status command.
  # Ignore pw-dump's initial graph and react only to subsequent mute changes;
  # this avoids treating status-query clients as state changes.
  micWaybarMonitor = pkgs.writeShellScript "mic-waybar-monitor" ''
    initial_dump=true
    ${pkgs.coreutils}/bin/stdbuf -oL ${pkgs.pipewire}/bin/pw-dump -m -N 2>/dev/null |
      while IFS= read -r line; do
        if $initial_dump; then
          if [[ "$line" == "]" ]]; then
            initial_dump=false
          fi
          continue
        fi

        case "$line" in
          *'"mute":'*|*'"softMute":'*)
            # RTMIN+10 reruns only Waybar's custom/mic-status module.
            ${pkgs.procps}/bin/pkill -RTMIN+10 -x waybar 2>/dev/null || true
            ${pkgs.procps}/bin/pkill -RTMIN+10 -x .waybar-wrapped 2>/dev/null || true
            ;;
        esac
      done
  '';
in
{
  # Register only a named icon face; do not change any default text font.
  fonts.fontconfig.enable = true;
  home.packages = [ compactFont ];

  programs.waybar = {
    enable = true;
    settings = {
      mainBar = waybarConfig;
      # Keep Waybar's standard SNI watcher/host alive, without painting icons,
      # reserving desktop space or accepting input. Removing the tray entirely
      # would remove the protocol that Slack/Teams use to expose their badges.
      trayHost = {
        name = "chat-tray-host";
        mode = "invisible";
        position = "bottom";
        layer = "bottom";
        height = 1;
        width = 1;
        exclusive = false;
        passthrough = true;
        ipc = false;
        on-sigusr1 = "noop";
        modules-left = [ "tray" ];
        tray = baseWaybarConfig.tray;
      };
    };
    style = ../config/waybar/style.css;
  };

  systemd.user.services.mic-waybar-monitor = {
    Unit = {
      Description = "Signal Waybar when PipeWire microphone state changes";
      PartOf = [ "graphical-session.target" ];
      After = [ "pipewire.service" ];
    };
    Service = {
      ExecStart = micWaybarMonitor;
      Restart = "always";
      RestartSec = 1;
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };
}
