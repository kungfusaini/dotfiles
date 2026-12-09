{ pkgs, ... }:

{
  programs.bash.enable = true;

  programs.yazi = {
    enable = true;
    enableBashIntegration = true;
    # Keep the usual command name while allowing Yazi to change the parent shell's directory.
    shellWrapperName = "yazi";
    keymap = {
      mgr.prepend_keymap = [
        {
          on = "M";
          run = "plugin mount";
          desc = "Open mount manager";
        }
      ];
    };
    # Yazi's media rules use "play"; use the installed player instead of mpv.
    settings.opener.play = [
      {
        run = ''${pkgs.vlc}/bin/vlc -- "$@"'';
        orphan = true;
        desc = "Play in VLC";
        for = "unix";
      }
    ];
    plugins.mount = ../config/yazi/plugins/mount.yazi;
  };
}
