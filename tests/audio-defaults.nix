# nix build --impure --no-link --expr 'let f = builtins.getFlake (toString ./.);
#   c = f.nixosConfigurations.kirax1; in import ./tests/audio-defaults.nix {
#     inherit (c) pkgs; wireplumberConfig = c.config.services.pipewire.wireplumber.extraConfig; }'
{ pkgs, wireplumberConfig }:
let
  json = pkgs.formats.json { };
  routing = json.generate "20-system-defaults.conf" wireplumberConfig."20-system-defaults";
  isolated = json.generate "90-test-isolation.conf" {
    "wireplumber.profiles".main = {
      "monitor.alsa" = "disabled";
      "monitor.bluez" = "disabled";
      "monitor.bluez-midi" = "disabled";
      "monitor.v4l2" = "disabled";
      "monitor.libcamera" = "disabled";
    };
  };
in pkgs.runCommand "system-audio-defaults-tests" {
  nativeBuildInputs = with pkgs; [ python3 pipewire wireplumber pulseaudio dbus ];
} ''
  export HOME="$PWD/home" XDG_RUNTIME_DIR="$PWD/runtime"
  export XDG_CONFIG_HOME="$HOME/.config" XDG_STATE_HOME="$HOME/.local/state"
  export PIPEWIRE_REMOTE=pipewire-0 PULSE_SERVER="unix:$XDG_RUNTIME_DIR/pulse/native"
  export PYTHONDONTWRITEBYTECODE=1
  mkdir -p "$HOME" "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME/wireplumber/wireplumber.conf.d"
  chmod 700 "$XDG_RUNTIME_DIR"
  cp ${routing} "$XDG_CONFIG_HOME/wireplumber/wireplumber.conf.d/20-system-defaults.conf"
  cp ${isolated} "$XDG_CONFIG_HOME/wireplumber/wireplumber.conf.d/90-test-isolation.conf"
  dbus-run-session --config-file=${pkgs.dbus}/share/dbus-1/session.conf -- python3 ${./audio_defaults_live.py} ${../home/scripts/desktop/audio-output-picker.py} || {
    for log in *.log; do echo "=== $log ==="; tail -c 5000 "$log"; done
    exit 1
  }
  mkdir -p "$out"
  cp *.log "$out/"
''
