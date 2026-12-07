{ lib, stdenvNoCC, makeWrapper, python3, nodejs, kitty, neovim, hyprland, libnotify, systemd, callPackage, projectObject, dolphin }:
let
  python = python3.withPackages (p: [ p.pyyaml ]);
  control = callPackage ../hyprland-control { inherit hyprland; };
in stdenvNoCC.mkDerivation {
  pname = "arcane-authoring";
  version = "0.1.0";
  src = lib.cleanSource ./.;
  nativeBuildInputs = [ makeWrapper python ];
  doCheck = true;
  checkPhase = ''
    PROJECT_WORKSPACE_EXEC_SOURCE=${projectObject}/bin/.project-workspace-exec-wrapped \
      PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=${control.pythonPath}:${projectObject}/lib \
      ${python}/bin/python -m unittest -v test_authoring
  '';
  installPhase = ''
    mkdir -p "$out/lib/arcane-authoring" "$out/bin"
    cp authoring.py entries.py "$out/lib/arcane-authoring/"
    makeWrapper ${python}/bin/python "$out/bin/arcane-authoring" \
      --add-flags "$out/lib/arcane-authoring/authoring.py" \
      --prefix PYTHONPATH : "${control.pythonPath}:${projectObject}/lib" \
      --prefix PATH : "${lib.makeBinPath [ projectObject nodejs kitty neovim hyprland libnotify systemd dolphin ]}"
  '';
  meta = {
    description = "Private stream-scoped Neovim, Pi and hot-reloading Codex authoring view";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
  };
}
