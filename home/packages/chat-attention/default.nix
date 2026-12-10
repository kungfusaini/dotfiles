{ lib, stdenvNoCC, makeWrapper, python3, systemd, dbus, hyprland }:
let
  testPython = python3.withPackages (ps: [ ps.dbus-next ps.pyqt6 ]);
in
stdenvNoCC.mkDerivation {
  pname = "chat-attention-prototype";
  version = "0.1.0";
  src = ./.;
  nativeBuildInputs = [ makeWrapper ];
  nativeCheckInputs = [ testPython systemd dbus ];
  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    export PYTHONDONTWRITEBYTECODE=1
    export CHAT_ATTENTION_ZAPZAP_HOOK=${../../config/hypr/zapzap-whatsapp-title}
    unset HYPRLAND_INSTANCE_SIGNATURE WAYLAND_DISPLAY DISPLAY
    dbus-run-session --config-file=tests/session.conf -- env CHAT_ATTENTION_PRIVATE_BUS=1 \
      ${testPython}/bin/python3 -m unittest discover -s tests -v
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin" "$out/lib/chat-attention" "$out/share/doc/chat-attention"
    cp attention.py "$out/lib/chat-attention/attention.py"
    cp README.md "$out/share/doc/chat-attention/README.md"
    makeWrapper ${python3}/bin/python3 "$out/bin/chat-attention-prototype" \
      --add-flags "$out/lib/chat-attention/attention.py" \
      --prefix PATH : ${lib.makeBinPath [ systemd hyprland ]}
    runHook postInstall
  '';
  meta = {
    description = "Isolated read-only proof of chat app attention badge aggregation";
    mainProgram = "chat-attention-prototype";
    platforms = lib.platforms.linux;
  };
}
