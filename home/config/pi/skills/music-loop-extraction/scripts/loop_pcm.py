"""Bounded PCM edits, not musical inference. See --help and the skill workflow."""
import argparse
import array
import hashlib
import json
from pathlib import Path
import sys
import wave

MAX_BYTES = 256 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read_pcm(path):
    before = digest(path)
    with wave.open(str(path), 'rb') as f:
        rate, channels, width, count = f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()
        require(f.getcomptype() == 'NONE' and width == 2, 'Decode to PCM16 WAV first')
        require(channels in (1, 2) and rate > 0, 'Mono/stereo PCM required')
        require(0 < count * channels * width <= MAX_BYTES, 'Use a bounded excerpt (maximum 256 MiB PCM)')
        data = f.readframes(count)
    require(len(data) == count * channels * width, 'Truncated WAV')
    require(digest(path) == before, 'Input changed while reading')
    return data, (rate, channels), count, before


def build(args):
    data, fmt, frames, source_hash = read_pcm(args.input)
    rate, channels = fmt
    stride = channels * 2
    inputs = {str(args.input): source_hash}
    meta = {'operation': args.operation, 'sample_rate': rate, 'channels': channels,
            'inputs_sha256': inputs, 'listening_acceptance': 'pending',
            'musical_inference': 'none; caller supplies boundaries and intended entry'}
    if args.operation == 'extract':
        require(0 <= args.start_frame < args.end_frame <= frames, 'Invalid source frame range')
        unit = data[args.start_frame*stride:args.end_frame*stride]
        count = args.end_frame - args.start_frame
        require(0 <= args.fade_ms <= 20, 'Fade must be between 0 and 20 ms')
        fade = round(rate * args.fade_ms / 1000)
        require(2 * fade < count, 'Fade is too long for the loop')
        if fade:
            require(fade >= 2, 'Fade requires at least two frames')
            pcm = array.array('h')
            pcm.frombytes(unit)
            if sys.byteorder != 'little':
                pcm.byteswap()
            for i in range(fade):
                gain = i / (fade - 1)
                for ch in range(channels):
                    a, b = i*channels+ch, (count-1-i)*channels+ch
                    pcm[a] = round(pcm[a] * gain)
                    pcm[b] = round(pcm[b] * gain)
            if sys.byteorder != 'little':
                pcm.byteswap()
            unit = pcm.tobytes()
        prefix = b''
        meta.update(source_start_frame=args.start_frame, source_end_frame=args.end_frame,
                    fade_ms=args.fade_ms, tempo_processing='none')
    elif args.operation == 'rotate':
        require(0 < args.frames < frames, 'Rotation must lie inside the loop')
        cut = args.frames * stride
        unit = data[cut:] + data[:cut]
        old_seam = len(data) - cut
        require(unit[old_seam:] + unit[:old_seam] == data, 'Inverse rotation failed')
        require(unit[-stride:] + unit[:stride] == data[cut-stride:cut+stride], 'Rotation boundary mismatch')
        count, prefix = frames, b''
        meta.update(rotation_frames=args.frames, rotation_seconds=args.frames/rate,
                    old_seam_now_at_frame=frames-args.frames, exact_inverse_verified=True,
                    processing='Exact circular PCM rotation; no fades/stretching')
    else:
        unit, loop_fmt, count, loop_hash = read_pcm(args.loop)
        inputs[str(args.loop)] = loop_hash
        require(loop_fmt == fmt, 'Intro and loop sample rate/channels must match')
        entry = args.entry_frame
        context = min(round(rate * .1), count)
        require(context > 0 and context <= entry <= frames-context, 'Entry needs source context on both sides')
        require(unit[:context*stride] == data[entry*stride:(entry+context)*stride],
                'Loop entry does not exactly match source context; check offsets, fades, quantization and processing')
        prefix = data[:entry*stride]
        combined_context = prefix[-context*stride:] + unit[:context*stride]
        require(combined_context == data[(entry-context)*stride:(entry+context)*stride], 'Intro continuity failed')
        meta.update(intro_frames=entry, intro_seconds=entry/rate,
                    transition_context_frames_each_side=context,
                    exact_source_transition_verified=True)
    require(1 <= args.repeats <= 16, 'Repeats must be between 1 and 16')
    total = len(prefix) + len(unit) * args.repeats
    require(total <= MAX_BYTES, 'Preview exceeds 256 MiB; use fewer repeats')
    preview = prefix + unit * args.repeats
    require(all(preview[len(prefix)+i*len(unit):len(prefix)+(i+1)*len(unit)] == unit
                for i in range(args.repeats)), 'Preview cycle verification failed')
    meta.update(loop_frames=count, loop_seconds=count/rate, loop_start_frame=len(prefix)//stride,
                loop_end_frame=len(prefix)//stride+count, preview_repeats=args.repeats,
                preview_frames=len(preview)//stride,
                note='Finite preview, not an infinite player; technical checks do not establish musical acceptance')
    return unit, preview, fmt, meta


def run(args):
    require(not args.output.exists(), 'Output directory already exists; preserve earlier variants')
    unit, preview, (rate, channels), meta = build(args)
    for path, before in meta['inputs_sha256'].items():
        require(digest(path) == before, 'Input changed before output')
    args.output.mkdir(parents=True, exist_ok=False)
    outputs = {}
    for name, payload in [('loop.wav', unit), ('preview.wav', preview)]:
        path = args.output / name
        with wave.open(str(path), 'wb') as f:
            f.setnchannels(channels)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(payload)
        with wave.open(str(path), 'rb') as f:
            require(f.getnframes() == len(payload)//(channels*2), 'Output frame count mismatch')
            require(f.readframes(f.getnframes()) == payload, 'Output PCM readback mismatch')
        outputs[name] = digest(path)
    for path, before in meta['inputs_sha256'].items():
        require(digest(path) == before, 'Input changed; inspect retained evidence')
    meta['outputs_sha256'] = outputs
    (args.output / 'provenance.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2))


def main():
    p = argparse.ArgumentParser(description='Non-destructive PCM16 loop extract/rotate/intro helpers; no musical inference')
    sub = p.add_subparsers(dest='operation', required=True)
    for name in ('extract', 'rotate', 'intro'):
        q = sub.add_parser(name)
        q.add_argument('input', type=Path, help='Decoded PCM16 WAV; bounded excerpt or accepted loop')
        q.add_argument('output', type=Path, help='New variant directory; never overwritten')
        q.add_argument('--repeats', type=int, default=3, help='Finite preview cycles (1–16)')
        if name == 'extract':
            q.add_argument('--start-frame', type=int, required=True)
            q.add_argument('--end-frame', type=int, required=True)
            q.add_argument('--fade-ms', type=float, default=0, help='Explicit linear endpoint fades, default none, max 20 ms')
        elif name == 'rotate':
            q.add_argument('--frames', type=int, required=True, help='Move this many initial frames to the end exactly')
        else:
            q.add_argument('--loop', type=Path, required=True, help='Accepted loop with entry matching source PCM')
            q.add_argument('--entry-frame', type=int, required=True, help='Loop entry in decoded source; not a guessed beat')
    args = p.parse_args()
    try:
        run(args)
    except (ValueError, OSError, EOFError, wave.Error) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
