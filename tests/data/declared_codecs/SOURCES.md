The clips of `tests/test_every_declared_codec_plays_e2e.py`: one second of each codec in each container the engine declares (five
seconds for HE-AAC), and `manifest.json` with the types a page asks about. Made once, with ffmpeg on an ubuntu-24.04 runner.

- Video: `-f lavfi -i testsrc2=size=320x240:rate=30:duration=1`; audio: `-f lavfi -i sine=frequency=440:sample_rate=48000:duration=1`.
- H.264 `-c:v libx264 -profile:v baseline|main|high -level:v 3.0 -pix_fmt yuv420p`; HEVC `-c:v libx265 -profile:v main|main10`
  with `-tag:v hvc1` in mp4; AV1 `-c:v libaom-av1 -cpu-used 8 -b:v 300k`; VP8 `-c:v libvpx`; VP9 `-c:v libvpx-vp9` (profile 2
  for `vp9-p2`); audio `aac -b:a 96k`, `libopus -b:a 64k`, `libvorbis`, `libmp3lame`, `flac`, `pcm_s16le`.
- HE-AAC: a `-c copy` remux of Firefox's `dom/media/mediasource/test/whitenoise-he-aac-5s.mp4` (the runner has no SBR encoder).
- `*.frag.*`: the Media Source copy of an mp4, a `-c copy` remux of the finished file with
  `-movflags frag_keyframe+empty_moov+default_base_moof`, so the codec configuration box is in the `moov`.
