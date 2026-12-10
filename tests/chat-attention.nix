# Opt-in real rendering/protocol test; no host apps, messages, input or audio.
{ pkgs, homeConfig, hyprland }:
let
  python = pkgs.python3.withPackages (p: [ p.dbus-next p.dbus-python p.pillow ]);
  privateX11 = pkgs.callPackage ../home/packages/private-x11 { };
  reader = pkgs.callPackage ../home/packages/chat-attention { inherit hyprland; };
  settings = homeConfig.programs.waybar.settings;
  base = builtins.fromJSON (builtins.readFile ../home/config/waybar/config);
  expected = [ "custom/working-agents" ] ++ (map (m: if m == "tray" then "custom/chat-attention" else m) base.modules-right);
  config = assert settings.mainBar.modules-right == expected;
    assert settings.mainBar.modules-left == base.modules-left;
    assert settings.mainBar.modules-center == base.modules-center;
    assert settings.mainBar.spacing == base.spacing;
    assert settings.trayHost.mode == "invisible" && !settings.trayHost.exclusive && settings.trayHost.passthrough;
    assert settings.mainBar."custom/chat-attention".on-click == ''${hyprland}/bin/hyprctl eval 'hl.dsp.focus({workspace="name:comms"})' '';
    pkgs.writeText "chat-attention-test.json" (builtins.toJSON [
      (settings.mainBar // {
        modules-left = [ ];
        modules-center = [ ];
        modules-right = [ "custom/chat-attention" "custom/sentinel" ];
        "custom/sentinel" = { format = "SENTINEL"; tooltip = false; };
      })
      settings.trayHost
    ]);
in pkgs.writeShellApplication {
  name = "chat-attention-live-test";
  runtimeInputs = [ python pkgs.labwc pkgs.waybar pkgs.grim pkgs.systemd pkgs.dbus ];
  text = ''
    exec ${privateX11}/bin/private-x11-run dbus-run-session \
      --config-file=${../home/packages/chat-attention/tests/session.conf} -- \
      ${python}/bin/python ${./chat_attention_live.py} \
      --config ${config} --style ${../home/config/waybar/style.css} \
      --reader ${reader}/lib/chat-attention/attention.py --wrapper ${settings.mainBar."custom/chat-attention".exec} \
      --fonts ${pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts pkgs.font-awesome ]; }}
  '';
}
