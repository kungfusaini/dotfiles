{ pkgs, ... }:

let
  # The CS42L45 headphone jack reports unplugged even with working speakers
  # attached. Keep its output manually selectable; leave microphone detection
  # and every other codec unchanged. Remove this workaround once sensing works.
  manualHeadphoneUcm = pkgs.runCommand "kirax1-manual-headphone-ucm" { } ''
    mkdir -p "$out"
    cp -a ${pkgs.alsa-ucm-conf}/share/alsa/ucm2/. "$out/"
    chmod u+w "$out/sof-soundwire/cs42l45.conf"
    substituteInPlace "$out/sof-soundwire/cs42l45.conf" \
      --replace-fail 'JackControl "cs42l45 OT 43 Headphone Jack"' '# Jack sensing disabled: manual output selection'
  '';
in
{
  services.pulseaudio.enable = false;
  security.rtkit.enable = true;

  systemd.user.services.wireplumber.environment.ALSA_CONFIG_UCM2 =
    "${manualHeadphoneUcm}";

  services.pipewire = {
    enable = true;
    alsa.enable = true;
    alsa.support32Bit = true;
    pulse.enable = true;

    # One system input/output default, not remembered per-app hardware targets.
    # These are the setting names in the pinned WirePlumber 0.5.14 package.
    wireplumber.extraConfig."20-system-defaults" = {
      "wireplumber.settings" = {
        "linking.allow-moving-streams" = true;
        "linking.follow-default-target" = true;
        "node.stream.restore-target" = false;
      };
      "monitor.alsa.rules" = [
        {
          matches = [ { "node.name" = "~alsa_output.*HiFi__Headphones__sink"; } ];
          # Sensing is broken: keep the jack selectable, but below speakers
          # and HDMI for automatic fallback. Explicit selection still wins.
          actions.update-props."priority.session" = 100;
        }
        {
          matches = [ { "node.name" = "~alsa_output.*HiFi__Speaker__sink"; } ];
          actions.update-props."priority.session" = 1000;
        }
      ];
    };

    # Use high-quality A2DP for normal playback, automatically switch to the
    # negotiated HFP headset codec while the Bluetooth mic is in use, and
    # restore A2DP when the recording stream closes.
    wireplumber.extraConfig."10-bluetooth-headset" = {
      "wireplumber.settings" = {
        "bluetooth.autoswitch-to-headset-profile" = true;
      };

      "monitor.bluez.properties" = {
        # Keep WirePlumber's default A2DP/HFP roles and codec negotiation.
        # mSBC is an HFP fallback; this does not override supported LC3-SWB.
        "bluez5.enable-sbc-xq" = true;
        "bluez5.enable-msbc" = true;
      };

      "monitor.bluez.rules" = [
        {
          matches = [
            { "device.name" = "~bluez_card.*"; }
          ];
          actions.update-props = {
            "bluez5.auto-connect" = [ "a2dp_sink" ];
            # Adapt bitrate to radio conditions instead of forcing maximum LDAC.
            "bluez5.a2dp.ldac.quality" = "auto";
          };
        }
      ];
    };
  };
}
