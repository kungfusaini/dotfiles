{ config, ... }:

{
  # Data mount, not checkout-dependent configuration. The root-owned backing
  # directory refuses local writes whenever the network mount is unavailable.
  home.file."portal".source = config.lib.file.mkOutOfStoreSymlink "/mnt/portal";
}
