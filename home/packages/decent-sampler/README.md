# Decent Sampler

Pinned upstream Nixpkgs package definition for Decent Sampler 1.43.2, evaluated
with this system's locked dependencies. The definition and upstream native binary
archive are content-hashed. No Wine, custom sampler, or checkout runtime dependency.

`home/modules/laptop-instrument.nix` exposes the standalone application/desktop
launcher and manages `~/.vst3/DecentSampler.vst3` for normal Ardour discovery.
An already-running Ardour may require its plugin manager to rescan, or a restart
when convenient; activation does not close/restart Ardour or edit music sessions.

The player is proprietary and free of charge; libraries are separate and have
independent licenses. This install does not sign in, buy content, download an
instrument collection, or seed/overwrite application preferences.

The earlier temporary 1.18.1 trial needed extra scanner library paths. The
maintained 1.43.2 build resolves its VST3 dependencies without those process-local
workarounds; verify with the private scanner probe before deployment. Do not add
broad `LD_LIBRARY_PATH` changes to Ardour or the user's desktop environment.

**Playback remains unverified:** the isolated trial restored the instrument UI
and saved mappings but captured silence. Installation/discovery is not a claim
that MIDI/audio, nested search, realistic instruments, or the complete browsing
workflow have passed acceptance. Music Backlog TASK-20/doc-5 and repository
artifact `docs/decent-sampler-browser-trial.md` retain the exact trial evidence.

Primary sources:

- https://www.decentsamples.com/product/decent-sampler-plugin/
- https://github.com/NixOS/nixpkgs/blob/f13cc2263db2091fb4650f8029eb334455cbde33/pkgs/by-name/de/decent-sampler/package.nix
