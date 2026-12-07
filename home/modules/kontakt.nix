{ kontakt-tools, ... }:
{
  # The native chainloader must discover the pinned implementation library and
  # host in Ardour's normal profile environment, not just during bridge sync.
  home.packages = [ kontakt-tools kontakt-tools.yabridge ];
  xdg.desktopEntries.native-access = {
    name = "Native Access (Kontakt trial)";
    comment = "Manage the separate Kontakt Player Wine environment";
    exec = "${kontakt-tools}/bin/native-access %u";
    terminal = false;
    categories = [ "AudioVideo" "Audio" ];
    mimeType = [ "x-scheme-handler/native-access" ];
  };
  xdg.mimeApps.defaultApplications."x-scheme-handler/native-access" = [ "native-access.desktop" ];
}
