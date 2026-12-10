{ teams-for-linux }:
# Preserve the upstream package, Electron, settings and launch behavior. The
# only app change makes a native zero badge distinguishable from startup.
teams-for-linux.overrideAttrs (old: {
  patches = (old.patches or [ ]) ++ [ ./teams-tray-badge.patch ];
})
