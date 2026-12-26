"""One second of every codec and container the product declares, made with ffmpeg on the runner.

HE-AAC cannot be encoded there (the distribution's fdk-aac has no SBR): its clips are remuxed from he-aac.frag.mp4,
Firefox's dom/media/mediasource/test/whitenoise-he-aac-5s.mp4 (five seconds, implicit SBR).

    python make_clips.py OUT_DIR

Writes the clips and OUT_DIR/manifest.json. A clip a tool cannot make is left out and named in OUT_DIR/missing.txt.
"""
import json
import subprocess
import sys
from pathlib import Path

VSRC = ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1"]
ASRC = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1"]
FRAG = ["-movflags", "frag_keyframe+empty_moov+default_base_moof"]
MIME = {
    ("video", "mp4"): "video/mp4", ("video", "webm"): "video/webm", ("video", "mkv"): "video/x-matroska",
    ("audio", "mp4"): "audio/mp4", ("audio", "webm"): "audio/webm", ("audio", "mkv"): "audio/x-matroska",
    ("audio", "ogg"): "audio/ogg", ("audio", "mp3"): "audio/mpeg", ("audio", "flac"): "audio/flac",
    ("audio", "wav"): "audio/wav",
}


def x264(profile):
    return ["-c:v", "libx264", "-profile:v", profile, "-level:v", "3.0", "-pix_fmt", "yuv420p"]


def x265(profile, pix):
    return ["-c:v", "libx265", "-profile:v", profile, "-pix_fmt", pix, "-x265-params", "log-level=error"]


def aom(pix):
    return ["-c:v", "libaom-av1", "-cpu-used", "8", "-b:v", "300k", "-pix_fmt", pix]


VIDEO = [
    ("h264-baseline", "avc1.42E01E", x264("baseline"), ["mp4", "mkv"]),
    ("h264-main", "avc1.4D401E", x264("main"), ["mp4", "mkv"]),
    ("h264-high", "avc1.64001E", x264("high"), ["mp4", "mkv"]),
    ("hevc-main", "hvc1.1.6.L90.B0", x265("main", "yuv420p"), ["mp4", "mkv"]),
    ("hevc-main10", "hvc1.2.4.L90.B0", x265("main10", "yuv420p10le"), ["mp4", "mkv"]),
    ("av1-8", "av01.0.04M.08", aom("yuv420p"), ["mp4", "webm", "mkv"]),
    ("av1-10", "av01.0.04M.10", aom("yuv420p10le"), ["mp4", "webm", "mkv"]),
    ("vp8", "vp8", ["-c:v", "libvpx", "-b:v", "300k", "-pix_fmt", "yuv420p"], ["webm", "mkv"]),
    ("vp9-p0", "vp09.00.30.08", ["-c:v", "libvpx-vp9", "-b:v", "300k", "-pix_fmt", "yuv420p"], ["mp4", "webm", "mkv"]),
    ("vp9-p2", "vp09.02.30.10", ["-c:v", "libvpx-vp9", "-profile:v", "2", "-b:v", "300k", "-pix_fmt", "yuv420p10le"], ["mp4", "webm", "mkv"]),
]
AUDIO = [
    ("aac-lc", "mp4a.40.2", ["-c:a", "aac", "-b:a", "96k"], ["mp4", "mkv"]),
    ("he-aac", "mp4a.40.5", None, ["mp4", "mkv"]),
    ("opus", "opus", ["-c:a", "libopus", "-b:a", "64k"], ["webm", "ogg", "mp4", "mkv"]),
    ("vorbis", "vorbis", ["-c:a", "libvorbis"], ["webm", "ogg", "mkv"]),
    ("mp3", "mp3", ["-c:a", "libmp3lame"], ["mp3", "mp4", "mkv"]),
    ("flac", "flac", ["-c:a", "flac"], ["flac", "mp4", "ogg", "mkv"]),
    ("wav-pcm", "1", ["-c:a", "pcm_s16le"], ["wav"]),
]
# The containers whose MIME a page names without a codecs parameter.
BARE = {"mp3", "flac"}


def run(args):
    done = subprocess.run(args, capture_output=True, text=True)
    if done.returncode != 0:
        print(" ".join(map(str, args)))
        print(done.stderr[-600:])
    return done.returncode == 0


def ffmpeg(*args):
    return run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)])


def types_of(kind, container, codec):
    mime = MIME[(kind, container)]
    if container in BARE:
        out = [mime, f'{mime}; codecs="{codec}"']
    else:
        out = [f'{mime}; codecs="{codec}"', mime]
    if container == "mkv":
        out.append(f'{kind}/matroska; codecs="{codec}"')
    return out


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    rows, missing = [], []
    for kind, table, source in (("video", VIDEO, VSRC), ("audio", AUDIO, ASRC)):
        for name, codec, args, containers in table:
            master = None
            if args is None:  # HE-AAC: no encoder with SBR on the runner
                master = ["-i", Path(__file__).with_name("he-aac.frag.mp4"), "-c", "copy"]
            for container in containers:
                ext = "m4a" if kind == "audio" and container == "mp4" else container
                base = f"{name}.{ext}"
                body = master if master is not None else [*source, *args]
                extra = ["-tag:v", "hvc1"] if name.startswith("hevc") and container == "mp4" else []
                muxer = ["-strict", "experimental", "-f", "mp4"] if container == "mp4" else []
                if not ffmpeg(*body, *extra, *muxer, out / base):
                    missing.append(f"{name}/{container}")
                    continue
                mse = base
                if container == "mp4":
                    mse = f"{name}.frag.{ext}"
                    frag = FRAG + (["-frag_duration", "200000"] if kind == "audio" else [])
                    # A remux of the finished file: its configuration box (av1C) is known before the first fragment.
                    if not ffmpeg("-i", out / base, "-c", "copy", *extra, *frag, *muxer, out / mse):
                        mse = None
                elif container == "wav":
                    mse = None
                rows.append({"id": name, "container": container, "kind": kind, "file": base, "mse": mse,
                             "types": types_of(kind, container, codec)})
    (out / "manifest.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (out / "missing.txt").write_text("\n".join(missing), encoding="utf-8")
    print(f"{len(rows)} clips, missing: {missing}")


if __name__ == "__main__":
    main()
