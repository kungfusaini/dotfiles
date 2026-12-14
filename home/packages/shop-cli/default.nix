{ lib, stdenvNoCC, fetchurl, nodejs_24, makeWrapper }:

stdenvNoCC.mkDerivation {
  pname = "shop-cli";
  version = "1.3.0";
  src = fetchurl {
    url = "https://registry.npmjs.org/@shopify/shop/-/shop-1.3.0.tgz";
    hash = "sha256-52JancrK/p9KbsunU0cOk1HkvZ9DNxwohEjxKCVAeHA=";
  };
  # The official npm release contains its WASI runtime and dependency-free Node
  # host. No npm install, lifecycle scripts, mutable skill installer or downloads.
  sourceRoot = "package";
  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/lib/shop-cli" "$out/bin" "$out/share/doc/shop-cli"
    cp -r bin lib skills package.json LICENSE "$out/lib/shop-cli/"
    makeWrapper ${nodejs_24}/bin/node "$out/bin/shop" \
      --add-flags "$out/lib/shop-cli/bin/shop.mjs"
    install -m644 ${./README.md} "$out/share/doc/shop-cli/README.md"
    install -m644 README.md "$out/share/doc/shop-cli/UPSTREAM.md"
    runHook postInstall
  '';
  doInstallCheck = true;
  nativeInstallCheckInputs = [ nodejs_24 ];
  installCheckPhase = ''
    runHook preInstallCheck
    SHOP_CLI_ROOT="$out/lib/shop-cli" SHOP_CLI_BIN="$out/bin/shop" \
      ${nodejs_24}/bin/node --test ${./smoke.test.mjs}
    runHook postInstallCheck
  '';
  meta = {
    description = "Official Shopify Shop CLI for catalog discovery and shopping";
    homepage = "https://github.com/Shopify/shop";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
    mainProgram = "shop";
  };
}
