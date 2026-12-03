{ lib, stdenvNoCC, python3, makeWrapper }:

stdenvNoCC.mkDerivation {
  pname = "release-cache";
  version = "1.0.0";
  src = lib.cleanSource ./.;
  nativeBuildInputs = [ python3 makeWrapper ];
  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    export PYTHONDONTWRITEBYTECODE=1
    python3 -m unittest discover -s tests -v
  '';
  installPhase = ''
    install -Dm644 release_cache.py "$out/lib/release-cache/release_cache.py"
    makeWrapper ${python3}/bin/python3 "$out/bin/release-cache" \
      --add-flags "$out/lib/release-cache/release_cache.py" \
      --set PYTHONDONTWRITEBYTECODE 1
    install -Dm644 README.md "$out/share/doc/release-cache/README.md"
  '';
  meta = {
    description = "Opt-in, locked retention of disposable Arcane and Elijah release-build caches";
    platforms = lib.platforms.linux;
    mainProgram = "release-cache";
  };
}
