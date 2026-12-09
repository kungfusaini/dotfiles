-- Actual Ardour reads, task-owned fixture only. Dialog/editor UI are mocked.
assert(os.getenv('HOME'):find('/tmp/work'), 'Probe requires isolated HOME')
AudioEngine:set_backend('None (Dummy)', '', '')
Session = assert(load_session('/tmp/work/fixture', 'fixture'))
local selected = {}
for t in Session:get_tracks():iter() do
  if t:name() == 'Selected' then
    for r in t:to_track():playlist():region_list():iter() do table.insert(selected, r) end
  end
end
assert(#selected == 2)
local function snapshot()
  local rows = {}
  for t in Session:get_tracks():iter() do
    for r in t:to_track():playlist():region_list():iter() do
      table.insert(rows, table.concat({r:to_stateful():id():to_s(), r:position():samples(),
        r:length():samples(), r:shift(), r:to_audioregion():scale_amplitude()}, '|'))
    end
  end
  return table.concat(rows, '\n')
end
local original = snapshot()
local opened = 0
Editor = {
  get_selection = function()
    return {regions = {regionlist = function() return {iter = function()
      local i = 0
      return function() i = i + 1; return selected[i] end
    end} end}}
  end,
  access_action = function(_, group, action)
    assert(group == 'Region' and action == 'pitch-shift-region')
    opened = opened + 1
  end
}
local messages, answer, cancel = {}, false, false
LuaDialog = {
  MessageType = {Info = 1, Question = 2}, ButtonType = {Close = 1, Yes_No = 2}, Response = {Yes = 1},
  Message = function(_, text, kind)
    table.insert(messages, text)
    return {run = function() if kind == 2 and answer then return 1 end; return 0 end}
  end,
  ProgressWindow = function()
    return {progress = function() return cancel end, canceled = function() return cancel end, done = function() end}
  end
}
ardour = function() end
assert(loadfile(os.getenv('TUNE_ACTION')))()
local action = factory()
action()
local correction = tonumber(messages[#messages]:match('Suggested correction: ([%+%-%.%d]+) cents'))
assert(correction and math.abs(correction - 17) <= 2, table.concat(messages, '\n'))
assert(opened == 0 and snapshot() == original)
cancel = true
action()
assert(messages[#messages]:find('Cancelled'), table.concat(messages, '\n'))
assert(opened == 0 and snapshot() == original)
cancel = false
answer = true
action()
assert(opened == 1 and snapshot() == original)
-- Repeated use has no cumulative effect: this action does not edit audio.
action()
assert(opened == 2 and snapshot() == original)
print('PASS: real selected-region reads, report, decline, cancellation, normal-dialog handoff; all clips unchanged')
selected = nil; action = nil; Editor = nil
collectgarbage()
Session = nil
collectgarbage()
close_session()
