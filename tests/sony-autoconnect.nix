# Evaluate from the actual configuration, then validate against Blueman's schema.
# nix build --impure --no-link --expr 'let f = builtins.getFlake (toString ./.);
#   c = f.nixosConfigurations.kirax1; in import ./tests/sony-autoconnect.nix {
#     inherit (c) pkgs; services = c.config.home-manager.users.sumeet.dconf.settings."org/blueman/plugins/autoconnect".services; }'
{ pkgs, services }:
assert toString services == "@a(ss) [@(ss) ('58:18:62:B5:3F:E4','00000000-0000-0000-0000-000000000000')]";
pkgs.runCommand "sony-autoconnect-schema-test" {
  nativeBuildInputs = [ pkgs.glib ];
} ''
  # Memory backend: never contact the user's dconf/session bus.
  export GSETTINGS_BACKEND=memory
  schemas=(${pkgs.blueman}/share/gsettings-schemas/*/glib-2.0/schemas)
  test "''${#schemas[@]}" = 1
  gsettings --schemadir "''${schemas[0]}" set org.blueman.plugins.autoconnect services \
    ${pkgs.lib.escapeShellArg (toString services)}
  touch "$out"
''
