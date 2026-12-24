{ lib, stdenv, fetchurl, autoPatchelfHook, makeWrapper
, libGL, vulkan-loader, wayland, libxkbcommon, libX11, libXcursor, libXi, libXrandr
}:

stdenv.mkDerivation rec {
  pname = "fashioncraft";
  version = "0.2.9";

  src = fetchurl {
    url = "https://github.com/opopina/fashioncraft/releases/download/v${version}/fashioncraft-${version}-linux-x86_64.tar.gz";
    hash = "sha256-n3Di8FkRRkdfnlvJkTek/CMx7QJdroE5C29ih3WXVto=";
  };

  sourceRoot = ".";
  nativeBuildInputs = [ autoPatchelfHook makeWrapper ];
  buildInputs = [ stdenv.cc.cc.lib ];
  dontBuild = true;
  dontConfigure = true;

  installPhase = ''
    runHook preInstall
    mkdir -p "$out"
    cp -r bin share "$out/"
    runHook postInstall
  '';

  postFixup = ''
    wrapProgram "$out/bin/fashioncraft" \
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [
        libGL vulkan-loader wayland libxkbcommon libX11 libXcursor libXi libXrandr
      ]}
    substituteInPlace "$out/share/applications/io.github.opopina.fashioncraft.desktop" \
      --replace-fail 'Exec=fashioncraft %f' "Exec=$out/bin/fashioncraft %f"
  '';

  meta = {
    description = "3D garment design, sewing patterns and cloth simulation";
    homepage = "https://github.com/opopina/fashioncraft";
    license = lib.licenses.mit;
    platforms = [ "x86_64-linux" ];
    mainProgram = "fashioncraft";
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}
