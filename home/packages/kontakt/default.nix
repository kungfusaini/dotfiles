{ lib, stdenvNoCC, python3, makeWrapper, bubblewrap, slirp4netns, niWine
, wineWow64Packages, yabridge, yabridgectl, coreutils, xorg-server, fetchurl }:
let
  # Publisher's last GitHub release: Codeberg's latest endpoint returns 503.
  ps32 = fetchurl {
    url = "https://github.com/ProjectSynchro/powershell-wrapper-for-wine/releases/download/v3.0.5/powershell32.exe";
    sha256 = "7ce1b10e34d379748c2c0c9c2f51e48183c79f86c2dee884d8ce3088590d7bd3";
  };
  ps64 = fetchurl {
    url = "https://github.com/ProjectSynchro/powershell-wrapper-for-wine/releases/download/v3.0.5/powershell64.exe";
    sha256 = "10dbd72ce69e3082d631921cccb6411672b629f9f82d6f6c1eedb7b4fa0d28a7";
  };
  # Never allow upstream's host-namespace Xvfb or mutable desktop registration.
  safeNi = niWine.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      cp ${ps32} src/ni_wine/data/powershell32.exe
      cp ${ps64} src/ni_wine/data/powershell64.exe
      ${python3}/bin/python ${./patch-upstream.py}
    '';
  });
in stdenvNoCC.mkDerivation {
  pname = "kontakt-tools";
  version = "0.1.0";
  src = ./.;
  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    PYTHONPATH=${safeNi}/${python3.sitePackages} \
      ${python3}/bin/python -m unittest discover -s . -p 'test_*.py' -v
  '';
  installPhase = ''
    mkdir -p $out/libexec/kontakt $out/bin
    cp *.py $out/libexec/kontakt/
    for command in kontakt-setup native-access kontakt-bridge; do
      makeWrapper ${python3}/bin/python $out/bin/$command \
        --add-flags "$out/libexec/kontakt/kontakt.py $command" \
        --set KONTAKT_NI ${safeNi} \
        --set KONTAKT_XVFB ${xorg-server}/bin/Xvfb \
        --set KONTAKT_WINE ${wineWow64Packages.staging} \
        --set KONTAKT_BWRAP ${bubblewrap}/bin/bwrap \
        --set KONTAKT_SLIRP ${slirp4netns}/bin/slirp4netns \
        --set KONTAKT_YABRIDGECTL ${yabridgectl}/bin/yabridgectl \
        --set KONTAKT_YABRIDGE_LIB ${yabridge}/lib \
        --prefix PATH : ${lib.makeBinPath [ coreutils wineWow64Packages.staging yabridge yabridgectl ]}
    done
    install -Dm644 README.md $out/share/doc/kontakt-tools/README.md
  '';
  passthru = { inherit safeNi yabridge yabridgectl; wine = wineWow64Packages.staging; };
  meta.description = "Separate Kontakt Player environment with isolated headless installation";
}
