{ lib, stdenvNoCC, python3 }:
stdenvNoCC.mkDerivation {
  pname = "cava-compact-font";
  version = "1.0";
  src = ./.;
  nativeBuildInputs = [ (python3.withPackages (p: [ p.fonttools ])) ];
  dontConfigure = true;
  buildPhase = ''
    runHook preBuild
    python build.py CavaCompact.ttf
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    python build.py --check CavaCompact.ttf
  '';
  installPhase = ''
    mkdir -p "$out/share/fonts/truetype"
    cp CavaCompact.ttf "$out/share/fonts/truetype/"
  '';
  meta = {
    description = "Eight slim, fixed-pitch frequency bar glyphs for Waybar CAVA";
    platforms = lib.platforms.all;
  };
}
