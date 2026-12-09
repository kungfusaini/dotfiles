{ callPackage }:

# Reuse the maintained upstream native package rather than the older version in
# our locked nixpkgs. Both this definition and its binary download are pinned.
# The player is proprietary/free-of-charge; instrument licenses are separate.
let
  recipe = builtins.fetchurl {
    url = "https://raw.githubusercontent.com/NixOS/nixpkgs/f13cc2263db2091fb4650f8029eb334455cbde33/pkgs/by-name/de/decent-sampler/package.nix";
    sha256 = "505919fbcc86d71803b1b7f6f559cb075daa8aa6d932f9e9e329926974c22d0b";
  };
in
callPackage recipe { }
