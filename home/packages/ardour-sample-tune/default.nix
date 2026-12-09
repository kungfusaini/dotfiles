{ runCommand, makeWrapper, python3, lua5_3, coreutils }:
let
  python = python3.withPackages (ps: [ ps.librosa ]);
in
runCommand "ardour-sample-tune" {
  nativeBuildInputs = [ makeWrapper lua5_3 ];
  meta.description = "Selection-aware Ardour action for conservative shared sample tuning";
} ''
  export HOME="$TMPDIR/home"
  mkdir -p "$HOME" "$out/bin" "$out/libexec" "$out/share/ardour/scripts"
  cp ${./analyze.py} "$out/libexec/analyze.py"
  makeWrapper ${coreutils}/bin/timeout "$out/bin/ardour-sample-tune-analyze" \
    --add-flags "90 ${python}/bin/python $out/libexec/analyze.py"
  substitute ${./action.lua} "$out/share/ardour/scripts/analyse_and_tune.lua" \
    --replace-fail '@analyzer@' "$out/bin/ardour-sample-tune-analyze"
  luac -p "$out/share/ardour/scripts/analyse_and_tune.lua"
  cp ${./analyze.py} analyze.py
  cp ${./test_analyze.py} test_analyze.py
  ${python}/bin/python -m unittest -v test_analyze
  mkdir -p "$out/share/doc/ardour-sample-tune"
  cp ${./README.md} "$out/share/doc/ardour-sample-tune/README.md"
''
