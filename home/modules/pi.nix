{ config, pkgs, lib, osConfig, ... }:

let
  modelDiscovery = pkgs.callPackage ../packages/pi-model-discovery { };
  browserAutomation = pkgs.callPackage ../packages/pi-browser { };
  arenaCli = pkgs.callPackage ../packages/arena-cli { };
  shopCli = pkgs.callPackage ../packages/shop-cli { };
  slackRead = pkgs.callPackage ../packages/pi-slack-read { };
  djiMedia = pkgs.callPackage ../packages/dji-media { };
  privateChat = pkgs.callPackage ../packages/pi-private {
    pi = lib.findFirst (p: (p.pname or "") == "pi-coding-agent")
      (throw "pi-private requires the host's Pi package") osConfig.users.users.sumeet.packages;
  };
  modelModePolicy = builtins.fromJSON (builtins.readFile ../config/pi/model-modes.json);
  defaultModelMode = builtins.head (builtins.filter (mode: mode.id == modelModePolicy.default) modelModePolicy.modes);

  musicLoopPython = pkgs.python3.withPackages (ps: [ ps.numpy ]);
  emojiPython = pkgs.python3.withPackages (ps: [ ps.pillow ]);
  emojiNormalizer = pkgs.writeShellApplication {
    name = "pi-normalize-emoji";
    text = ''
      exec ${emojiPython}/bin/python3 ${../scripts/normalize-emoji.py} "$@"
    '';
  };

  codex-imagegen = pkgs.python3Packages.buildPythonApplication {
    pname = "codex-imagegen-cli";
    version = "0.2.0";
    pyproject = true;

    src = pkgs.fetchFromGitHub {
      owner = "jdmnk";
      repo = "codex-imagegen-cli";
      rev = "bf126f9052723a93ed2dada138df08b66d10d560";
      hash = "sha256-ZnSDWmTCg5jONUz9VoMm51vNGL86nFp8Uya9ob6ezS4=";
    };

    postPatch = ''
      substituteInPlace pyproject.toml \
        --replace-fail 'hatchling>=1.32.0,<1.33' 'hatchling>=1.29.0,<1.33'
    '';

    build-system = [ pkgs.python3Packages.hatchling ];
    dependencies = [ pkgs.python3Packages.pillow ];
  };
in
{
  home.packages = [ modelDiscovery browserAutomation arenaCli shopCli slackRead djiMedia privateChat emojiNormalizer pkgs.python3 pkgs.curl ];

  systemd.user.services.pi-model-discovery = {
    Unit.Description = "Check the authenticated Codex model catalog without invoking models";
    Service = {
      Type = "oneshot";
      ExecStart = "${modelDiscovery}/bin/pi-model-discovery check";
      Environment = [
        "XDG_CONFIG_HOME=${config.xdg.configHome}"
        "XDG_STATE_HOME=${config.xdg.stateHome}"
        "PI_CODING_AGENT_DIR=${config.xdg.configHome}/pi/agent"
      ];
      UMask = "0077";
      Nice = 19;
      MemoryMax = "128M";
      TasksMax = 8;
      TimeoutStartSec = 60;
      NoNewPrivileges = true;
      PrivateTmp = true;
      ProtectSystem = "strict";
      ProtectHome = "read-only";
      ReadWritePaths = [ "${config.xdg.stateHome}/pi-model-discovery" ];
      RestrictSUIDSGID = true;
      LockPersonality = true;
      RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" "AF_INET6" ];
    };
  };
  systemd.user.timers.pi-model-discovery = {
    Unit.Description = "Check for Codex model catalog changes daily";
    Timer = {
      OnCalendar = "daily";
      Persistent = true;
      RandomizedDelaySec = 300;
      WakeSystem = false;
    };
    Install.WantedBy = [ "timers.target" ];
  };
  systemd.user.tmpfiles.rules = [
    "d ${config.xdg.stateHome}/pi-model-discovery 0700 - - -"
  ];

  xdg.configFile."pi/agent/bin/codex".source = "${pkgs.codex}/bin/codex";
  xdg.configFile."pi/agent/bin/codex-imagegen".source = "${codex-imagegen}/bin/codex-imagegen";
  xdg.configFile."pi/agent/AGENTS.md".source = ../config/pi/AGENTS.md;
  xdg.configFile."pi/agent/extensions/private.ts".text = builtins.replaceStrings
    [ "@privateChat@" ] [ "${privateChat}" ]
    (builtins.readFile ../config/pi/extensions/private.ts);
  xdg.configFile."pi/agent/extensions/dji-media.ts".text = builtins.replaceStrings
    [ "@djiMedia@" ] [ "${djiMedia}" ]
    (builtins.readFile ../config/pi/extensions/dji-media.ts);
  xdg.configFile."pi/agent/extensions/chatid.ts".source = ../config/pi/extensions/chatid.ts;
  xdg.configFile."pi/agent/extensions/command-terminal.ts".source = ../config/pi/extensions/command-terminal.ts;
  xdg.configFile."pi/agent/extensions/codex-imagegen.ts".source = ../config/pi/extensions/codex-imagegen.ts;
  xdg.configFile."pi/agent/extensions/model-modes.ts".source = ../config/pi/extensions/model-modes.ts;
  xdg.configFile."pi/agent/extensions/enumerate.ts".source = ../config/pi/extensions/enumerate.ts;
  xdg.configFile."pi/agent/extensions/nanogpt.ts".source = ../config/pi/extensions/nanogpt.ts;
  xdg.configFile."pi/agent/extensions/reload-all.ts".source = ../config/pi/extensions/reload-all.ts;
  xdg.configFile."pi/agent/extensions/review.ts".source = ../config/pi/extensions/review.ts;
  xdg.configFile."pi/agent/skills/codex-imagegen/SKILL.md".source = ../config/pi/skills/codex-imagegen/SKILL.md;
  xdg.configFile."pi/agent/skills/codex-imagegen/assets/emoji-style-reference.png".source = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/kungfusaini/pi-codex-imagegen/5aa8d0eaf7f0d20c072c6fb67af73704106eef86/presets/emoji/emoji-style-reference-sheet.png";
    hash = "sha256-yNTRG5cEY13Z9muUjPRlszQc1efghMZrErhjm1t5C/g=";
  };
  xdg.configFile."pi/agent/prompts/grill-me.md".source = ../config/pi/prompts/grill-me.md;
  xdg.configFile."pi/agent/skills/grill-me" = {
    source = ../config/pi/skills/grill-me;
    recursive = true;
  };
  # Local scope/spec adaptation; upstream provenance is retained alongside the skill.
  xdg.configFile."pi/agent/prompts/to-spec.md".source = ../config/pi/prompts/to-spec.md;
  xdg.configFile."pi/agent/skills/to-spec" = {
    source = ../config/pi/skills/to-spec;
    recursive = true;
  };
  xdg.configFile."pi/agent/prompts/to-tickets.md".source = ../config/pi/prompts/to-tickets.md;
  xdg.configFile."pi/agent/skills/to-tickets" = {
    source = ../config/pi/skills/to-tickets;
    recursive = true;
  };
  xdg.configFile."pi/agent/skills/nanogpt/SKILL.md".source = ../config/pi/skills/nanogpt/SKILL.md;
  xdg.configFile."pi/agent/skills/workstream/SKILL.md".source = ../config/pi/skills/workstream/SKILL.md;
  xdg.configFile."pi/agent/skills/browser/SKILL.md".source = ../config/pi/skills/browser/SKILL.md;
  xdg.configFile."pi/agent/skills/music-loop-extraction/SKILL.md".source = ../config/pi/skills/music-loop-extraction/SKILL.md;
  xdg.configFile."pi/agent/skills/music-loop-extraction/scripts/loop_pcm.py".source = ../config/pi/skills/music-loop-extraction/scripts/loop_pcm.py;
  xdg.configFile."pi/agent/skills/music-loop-extraction/references/workflow.md".source = ../config/pi/skills/music-loop-extraction/references/workflow.md;
  xdg.configFile."pi/agent/skills/music-loop-extraction/references/tools.md".text = builtins.replaceStrings
    [ "@python@" "@ffmpeg@" "@aubio@" ]
    [ "${musicLoopPython}" "${lib.getBin pkgs.ffmpeg}" "${lib.getBin pkgs.aubio}" ]
    (builtins.readFile ../config/pi/skills/music-loop-extraction/references/tools.md.in);
  xdg.configFile."pi/agent/skills/slack" = {
    source = ../config/pi/skills/slack;
    recursive = true;
  };
  xdg.configFile."pi/agent/skills/arena/SKILL.md".source = ../config/pi/skills/arena/SKILL.md;
  xdg.configFile."pi/agent/skills/command-center-roundup/SKILL.md".source = ../config/pi/skills/command-center-roundup/SKILL.md;
  xdg.configFile."pi/agent/skills/gemini-share-capture/SKILL.md" = {
    source = ../config/pi/skills/gemini-share-capture/SKILL.md;
    force = true; # Replace the pre-existing unmanaged skill during migration.
  };
  xdg.configFile."pi/agent/skills/gemini-share-capture/scripts/extract-gemini-share.py" = {
    source = ../config/pi/skills/gemini-share-capture/scripts/extract-gemini-share.py;
    force = true;
  };
  xdg.configFile."pi/agent/model-modes.json".source = ../config/pi/model-modes.json;

  xdg.configFile."pi/agent/settings.json".text = builtins.toJSON {
    lastChangelogVersion = "0.87.1";
    theme = "dark";
    defaultProvider = defaultModelMode.provider;
    defaultModel = defaultModelMode.model;
    defaultThinkingLevel = defaultModelMode.thinkingLevel;
    packages = [
      "npm:pi-web-access"
    ];
  };
}
