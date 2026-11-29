# nix build --impure --no-link --expr \
#   'let f = builtins.getFlake (toString ./.); in import ./tests/audio-output-picker.nix { pkgs = f.nixosConfigurations.kirax1.pkgs; }'
{ pkgs }:
pkgs.runCommand "audio-output-picker-tests" { nativeBuildInputs = [ pkgs.python3 ]; } ''
  export PYTHONDONTWRITEBYTECODE=1
  mkdir -p tests home/scripts/desktop
  cp ${./test_audio_output_picker.py} tests/test_audio_output_picker.py
  cp ${../home/scripts/desktop/audio-output-picker.py} home/scripts/desktop/audio-output-picker.py
  python3 -m unittest discover -s tests -p test_audio_output_picker.py -v
  touch "$out"
''
