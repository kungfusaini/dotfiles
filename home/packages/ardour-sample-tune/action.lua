ardour {
  ["type"] = "EditorAction",
  name = "Analyse Sample Tuning",
  description = "Estimate shared detuning from selected clips, then optionally open Ardour's normal Pitch Shift dialog. No automatic edits, key matching or individual-note correction."
}

function factory () return function ()
  local title = "Analyse Sample Tuning"
  local function message(text)
    LuaDialog.Message(title, text, LuaDialog.MessageType.Info, LuaDialog.ButtonType.Close):run()
  end
  if Session:transport_rolling() then
    message("Stop playback before analysing or tuning.")
    return
  end
  local regions = {}
  for r in Editor:get_selection().regions:regionlist():iter() do
    local ar = r:to_audioregion()
    if ar:isnil() then
      message("Select audio clips only, not MIDI.")
      return
    end
    if r:locked() or not ar:nth_plugin(0):isnil() then
      message("Unlock the selected clips and remove/bounce region FX first. No clips were changed.")
      return
    end
    local pl = r:playlist()
    if pl:isnil() then
      message("Select clips on the timeline, not in the source list.")
      return
    end
    if ar:to_readable():n_channels() > 2 then
      message("This action supports mono and stereo clips only.")
      return
    end
    table.insert(regions, {region = r, audio = ar, playlist = pl})
  end
  if #regions == 0 or #regions > 16 then
    message("Select between 1 and 16 audio clips on the timeline.")
    return
  end

  local rawpath, manifestpath = os.tmpname(), os.tmpname()
  local raw, manifest, pipe, progress
  local function cleanup()
    if raw then raw:close(); raw = nil end
    if manifest then manifest:close(); manifest = nil end
    if pipe then pipe:close(); pipe = nil end
    if progress then progress:done(); progress = nil end
    os.remove(rawpath)
    os.remove(manifestpath)
  end
  local function quote(s) return "'" .. s:gsub("'", "'\\''") .. "'" end
  local open_pitch_shift = false
  local ok, err = pcall(function()
    raw = assert(io.open(rawpath, "wb"))
    manifest = assert(io.open(manifestpath, "w"))
    local rate = Session:nominal_sample_rate()
    local memory = ARDOUR.DSP.DspShm(4096)
    local offset = 0
    progress = LuaDialog.ProgressWindow(title, true)
    for index, item in ipairs(regions) do
      -- Read CURRENT edited audio, not Rubberband's unprocessed master source.
      local readable = item.audio:to_readable()
      local length = readable:readable_length()
      local count = math.min(length, math.floor(rate * 2))
      if count < rate * 0.5 then error("A selected clip is shorter than half a second.") end
      local starts = {0}
      if length > count then
        starts = {0, math.floor((length - count) / 2), length - count}
      end
      for channel = 0, readable:n_channels() - 1 do
        for _, start in ipairs(starts) do
          assert(manifest:write(string.format("%d\t%d\t%d\n", index, offset, count)))
          local pos = 0
          while pos < count do
            local n = readable:read(memory:to_float(0), start + pos, math.min(4096, count - pos), channel)
            if n <= 0 then error("Could not read selected clip audio.") end
            local data = memory:to_float(0):array()
            local packed = {}
            for i = 1, n do packed[i] = string.pack("<f", data[i]) end
            assert(raw:write(table.concat(packed)))
            pos = pos + n
          end
          offset = offset + count
          if progress:progress((index - 1) / #regions, "Reading " .. item.region:name()) then
            error("Cancelled. No clips were changed.")
          end
        end
      end
    end
    assert(raw:close()); raw = nil
    assert(manifest:close()); manifest = nil
    progress:progress(1, "Estimating tuning locally (may take a few seconds)...")
    -- No user-controlled source names or paths enter a shell command.
    local command = quote("@analyzer@") .. " --raw " .. quote(rawpath)
      .. " --manifest " .. quote(manifestpath) .. " --rate " .. tostring(rate)
    pipe = assert(io.popen(command, "r"))
    local report = pipe:read("*a")
    local success = pipe:close(); pipe = nil
    progress:done(); progress = nil
    if not success then error("The tuning analyser failed. No clips were changed.") end
    local refusal = report:match("^REFUSE\t([^\n]+)")
    if refusal then message(refusal .. "\nNo clips were changed."); return end
    local cents = tonumber(report:match("^OK\t([%d%.%-]+)\n"))
    if not cents or cents ~= cents or math.abs(cents) >= 45 then error("Invalid analyser result.") end
    if math.abs(cents) < 2 then
      message("The selected clips appear already in tune (within 2 cents). No clips were changed.")
      return
    end
    local text = string.format(
      "Estimated shared tuning: %+.1f cents from A=440 equal temperament.\n\nSuggested correction: %+.1f cents for the %d selected clips.\nIf using a pitch percentage: %.4f%%.\n\nOpen Ardour's Pitch Shift dialog? Enter the correction there; it is NOT filled in automatically. Leave octaves and semitones at zero when using cents.\n\nThis does not match keys or tune individual strings. Mixer effects are not analysed. No clips have been changed.",
      -cents, cents, #regions, 100 * 2 ^ (cents / 1200))
    local answer = LuaDialog.Message(title, text, LuaDialog.MessageType.Question, LuaDialog.ButtonType.Yes_No):run()
    open_pitch_shift = answer == LuaDialog.Response.Yes
  end)
  cleanup()
  if not ok then message(tostring(err)); return end
  if open_pitch_shift then
    if Session:transport_rolling() then message("Stop playback before opening Pitch Shift."); return end
    Editor:access_action("Region", "pitch-shift-region")
  end
end end
