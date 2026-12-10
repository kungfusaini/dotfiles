# Opt-in, isolated rendering/audio check; never connects to the live desktop.
{ pkgs, homeConfig }:
let
  python = pkgs.python3.withPackages (p: [ p.pillow ]);
  privateX11 = pkgs.callPackage ../home/packages/private-x11 { };
  compactFont = pkgs.callPackage ../home/packages/cava-compact-font { };
  config = pkgs.writeText "waybar-visualizer-test.json" (builtins.toJSON {
    layer = "top";
    position = "top";
    height = 30;
    spacing = 8;
    modules-right = [ "cava" "custom/volume" ];
    cava = homeConfig.programs.waybar.settings.mainBar.cava;
    "custom/volume" = { format = "65%"; tooltip = false; };
  });
in pkgs.writeShellApplication {
  name = "waybar-visualizer-test";
  runtimeInputs = [ python pkgs.labwc pkgs.waybar pkgs.pipewire pkgs.wireplumber pkgs.grim ];
  text = ''
    export VISUALIZER_TEST_CONFIG=${config}
    export VISUALIZER_TEST_STYLE=${../home/config/waybar/style.css}
    exec ${privateX11}/bin/private-x11-run ${python}/bin/python ${./waybar_visualizer_live.py} \
      --config "$VISUALIZER_TEST_CONFIG" --style "$VISUALIZER_TEST_STYLE" \
      --fonts ${pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts compactFont ]; }} "$@"
  '';
}
