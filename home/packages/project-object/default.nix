{ lib
, stdenvNoCC
, makeWrapper
, wrapGAppsHook4
, gobject-introspection
, python3
, gtk4
, libadwaita
, kitty
, neovim
, hyprland
, libnotify
, vivaldi
, libsecret
, fd
, git
, callPackage
, backlogLauncher ? null
}:

let
  pythonEnv = python3.withPackages (packages: [ packages.pygobject3 ]);
  control = callPackage ../hyprland-control { inherit hyprland; };
in
stdenvNoCC.mkDerivation {
  pname = "project-object";
  version = "0.4.0";
  src = lib.cleanSourceWith {
    src = ./.;
    filter = path: type:
      let relative = lib.removePrefix (toString ./. + "/") (toString path);
      in relative == "bin" || lib.hasPrefix "bin/" relative
        || relative == "lib" || lib.hasPrefix "lib/" relative
        || relative == "integrations" || lib.hasPrefix "integrations/" relative;
  };

  nativeBuildInputs = [ makeWrapper wrapGAppsHook4 gobject-introspection pythonEnv ];
  buildInputs = [ gtk4 libadwaita ];
  dontWrapGApps = true;

  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin" "$out/lib" "$out/share/project-object/pi/skills"
    cp bin/project-picker bin/project-picker-gui bin/project-picker-tui bin/project-snapshot bin/project-terminal bin/project-workspace-exec bin/project-api bin/project-browser bin/project-browser-host bin/project-file-open "$out/bin/"
    cp lib/attention_stack.py lib/project_object.py lib/api_access.py lib/oauth2.py lib/freeagent_oauth.py lib/agent_browser.py lib/browser_protocol.py lib/browser_restore.py lib/browser_confirmation.py "$out/lib/"
    cp integrations/pi/project-object.ts "$out/share/project-object/pi/"
    cp -R integrations/pi/skills/init "$out/share/project-object/pi/skills/"
    chmod 0555 "$out/bin/project-picker" "$out/bin/project-picker-gui" "$out/bin/project-picker-tui" "$out/bin/project-snapshot" "$out/bin/project-terminal" "$out/bin/project-workspace-exec" "$out/bin/project-api" "$out/bin/project-browser" "$out/bin/project-browser-host" "$out/bin/project-file-open" "$out/share/project-object/pi/skills/init/scripts/mark.py"
    patchShebangs "$out/bin"
    wrapProgram "$out/bin/project-picker" --prefix PYTHONPATH : ${control.pythonPath}
    runHook postInstall
  '';

  postFixup = ''
    wrapGApp "$out/bin/project-picker-gui" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ fd git neovim hyprland libnotify ]} \
      --set PROJECT_OBJECT_TERMINAL "$out/bin/project-terminal" \
      ${lib.optionalString (backlogLauncher != null) ''--set PROJECT_OBJECT_BACKLOG "${backlogLauncher}/bin/project-backlog"''}
    wrapProgram "$out/bin/project-picker-tui" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ git kitty neovim hyprland libnotify ]} \
      --set PROJECT_OBJECT_TERMINAL "$out/bin/project-terminal" \
      ${lib.optionalString (backlogLauncher != null) ''--set PROJECT_OBJECT_BACKLOG "${backlogLauncher}/bin/project-backlog"''}
    wrapProgram "$out/bin/project-snapshot" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ hyprland ]}
    wrapProgram "$out/bin/project-api" \
      --prefix PATH : ${lib.makeBinPath [ libsecret ]}
    wrapProgram "$out/bin/project-terminal" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ git kitty hyprland libnotify ]}
    wrapProgram "$out/bin/project-workspace-exec" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ hyprland ]}
    wrapGApp "$out/bin/project-browser" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ hyprland libnotify vivaldi ]}
    wrapProgram "$out/bin/project-file-open" \
      --prefix PYTHONPATH : ${control.pythonPath} \
      --prefix PATH : ${lib.makeBinPath [ hyprland libnotify vivaldi kitty neovim ]}
  '';

  meta = {
    description = "System-wide Hyprland project picker and project-aware terminal";
    platforms = lib.platforms.linux;
    license = lib.licenses.mit;
  };
}
