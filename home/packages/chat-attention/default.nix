{ lib, stdenvNoCC, makeWrapper, python3, systemd, dbus, hyprland, nodejs, callPackage }:
let
  runtimePython = python3.withPackages (ps: [ ps.dbus-python ]);
  testPython = python3.withPackages (ps: [ ps.dbus-next ps.pyqt6 ps.dbus-python ]);
  teamsAttention = callPackage ./teams-package.nix { };
in
stdenvNoCC.mkDerivation {
  pname = "chat-attention-prototype";
  version = "0.1.0";
  src = ./.;
  nativeBuildInputs = [ makeWrapper ];
  nativeCheckInputs = [ testPython systemd dbus nodejs ];
  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    export PYTHONDONTWRITEBYTECODE=1
    export CHAT_ATTENTION_ZAPZAP_HOOK=${../../config/hypr/zapzap-whatsapp-title}
    export CHAT_ATTENTION_TEAMS_ASAR=${teamsAttention}/share/teams-for-linux/app.asar
    unset HYPRLAND_INSTANCE_SIGNATURE WAYLAND_DISPLAY DISPLAY
    dbus-run-session --config-file=tests/session.conf -- env CHAT_ATTENTION_PRIVATE_BUS=1 \
      ${testPython}/bin/python3 -m unittest discover -s tests -v
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin" "$out/lib/chat-attention" "$out/share/doc/chat-attention"
    cp attention.py native_bus.py "$out/lib/chat-attention/"
    cp README.md "$out/share/doc/chat-attention/README.md"
    makeWrapper ${runtimePython}/bin/python3 "$out/bin/chat-attention-prototype" \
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
