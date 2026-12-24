{ lib, stdenvNoCC, python3, makeWrapper }:
stdenvNoCC.mkDerivation {
  pname = "pi-slack-read";
  version = "1.1.0";
  src = ./.;
  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/lib/pi-slack-read" "$out/bin" "$out/share/doc/pi-slack-read"
    install -m644 slack_read.py "$out/lib/pi-slack-read/"
    install -m644 README.md app-manifest.json app-manifest-dms.json "$out/share/doc/pi-slack-read/"
    makeWrapper ${python3}/bin/python3 "$out/bin/pi-slack-read" \
      --add-flags "$out/lib/pi-slack-read/slack_read.py"
    runHook postInstall
  '';
  doInstallCheck = true;
  nativeInstallCheckInputs = [ python3 ];
  installCheckPhase = ''
    runHook preInstallCheck
    SLACK_READ_MODULE="$out/lib/pi-slack-read/slack_read.py" \
      ${python3}/bin/python3 -B -m unittest discover -s . -p 'test_*.py' -v
    "$out/bin/pi-slack-read" --help >/dev/null
    runHook postInstallCheck
  '';
  meta = {
    description = "Read-only Slack research with project-scoped credentials and optional DM access";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
    mainProgram = "pi-slack-read";
  };
}
