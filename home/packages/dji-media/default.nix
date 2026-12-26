{ lib, stdenvNoCC, python3, makeWrapper, fetchFromGitHub, networkmanager }:
let
  # Same source revision as the earlier live-preview experiment. No automatic upgrades.
  osmo = fetchFromGitHub {
    owner = "luisreysan";
    repo = "osmo-client";
    rev = "96cff353fb2ea582ed2e9835b183a82aeecf430b";
    hash = "sha256-77769kFxEX0Y/9YdeAQHUQMIRdH+PWbr/mGkjCNEQIA=";
  };
  python = python3.withPackages (ps: [ ps.bleak ps.pillow ps.av ]);
in stdenvNoCC.mkDerivation {
  pname = "dji-media";
  version = "0.1.0";
  src = ./.;
  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/lib/dji-media" "$out/bin" "$out/share/doc/dji-media"
    install -m644 media.py camera.py "$out/lib/dji-media/"
    install -m644 README.md "$out/share/doc/dji-media/"
    install -m644 ${osmo}/LICENSE "$out/share/doc/dji-media/osmo-client-LICENSE"
    makeWrapper ${python}/bin/python3 "$out/bin/dji-media" \
      --add-flags "-B $out/lib/dji-media/media.py" \
      --prefix PYTHONPATH : "${osmo}" \
      --prefix PATH : "${lib.makeBinPath [ networkmanager ]}"
    runHook postInstall
  '';
  doInstallCheck = true;
  nativeInstallCheckInputs = [ python ];
  installCheckPhase = ''
    runHook preInstallCheck
    PYTHONDONTWRITEBYTECODE=1 ${python}/bin/python3 -m unittest discover -s . -p 'test_*.py' -v
    "$out/bin/dji-media" --help >/dev/null
    # Exercise the pinned upstream imports and handshake-only constructor without sockets/devices.
    PYTHONPATH=${osmo} ${python}/bin/python3 -B -c 'from client.app import App; from camlink.datalink import Datalink; import inspect; assert "start_live_view" in inspect.signature(Datalink).parameters'
    runHook postInstallCheck
  '';
  meta = {
    description = "Headless agent-first DJI media import and local catalogue";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
    mainProgram = "dji-media";
  };
}
