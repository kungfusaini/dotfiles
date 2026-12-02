{ lib, stdenvNoCC, makeWrapper, python3, systemd, backlog, scopes, projects ? [ ], newProjects ? false, defaultPorts ? [ 16600 19999 ] }:

let
  settings = builtins.toJSON {
    binary = "${backlog}/bin/backlog";
    inherit scopes projects newProjects defaultPorts;
  };
in stdenvNoCC.mkDerivation {
  pname = "project-backlog";
  version = "0.1.0";
  src = ./.;
  nativeBuildInputs = [ makeWrapper ];
  installPhase = ''
    mkdir -p "$out/bin" "$out/lib"
    cp project-backlog.py "$out/bin/project-backlog"
    cp connected_records.py "$out/bin/connected_records.py"
    cp ${../project-object/lib/project_object.py} "$out/lib/project_object.py"
    cat > "$out/lib/settings.json" <<'JSON'
    ${settings}
    JSON
    chmod 0555 "$out/bin/project-backlog"
    patchShebangs "$out/bin"
    wrapProgram "$out/bin/project-backlog" \
      --set PROJECT_BACKLOG_CONFIG "$out/lib/settings.json" \
      --prefix PATH : ${lib.makeBinPath [ python3 systemd ]}
  '';
  meta = {
    description = "Private scope-local Backlog.md records for Project Object";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
  };
}
