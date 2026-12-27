---
title: "Pinning fingerprint fields"
description: "Force specific fingerprint fields like GPU model or screen size while the rest stays seed-derived. Control exactly what stays random and what stays fixed."
parent: "Documentation"
nav_order: 4
---


# Pinning fingerprint fields

`pin` lets you **force specific fingerprint fields** to a fixed value while everything else stays seed-derived. Use it to replicate a known device (e.g. an NVIDIA 1080p laptop), test a specific GPU/screen combo, or hold down just one noisy signal that a target site weighs heavily.

By default, the fields that differ between real machines (the GPU, the screen, the thread count, the browsing history) are drawn from an integer seed, each knowing the fields it depends on, and the fields with one truth on a Windows desktop are constants. Pass the same `seed` and you get the same fingerprint; omit it and each session is fresh. `pin` sits on top of that: it overrides individual fields without giving up the seed for the rest.

```python
from invisible_playwright import InvisiblePlaywright

with InvisiblePlaywright(
    seed=42,
    pin={
        "gpu.renderer": "ANGLE (NVIDIA, NVIDIA GeForce GTX 980 Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "gpu.vendor":   "Google Inc. (NVIDIA)",
        "screen.width":  2560,
        "screen.height": 1440,
        "hardware.concurrency": 16,
    },
) as browser:
    ...
```

## How drawing and pinning interact

A pin is an **intervention**: it sets its field before the fields that are drawn for it, and those read the pinned value. The fields it was itself drawn for are not drawn again to explain it.

The generator draws each field knowing the ones it depends on:

- the GPU persona, vendor and renderer in one draw, decides the real device behind it;
- the device decides the processor: an integrated GPU comes with the family of processors that carry it, and a card with a family drawn on its own. `hardware.concurrency` is a thread count of the processors of that family, weighed by the physical cores Firefox's hardware report counts;
- the screen is drawn on its own, from the screens Windows machines have and the scales Windows offers on each: no GPU decides it.

When you pin a field:

1. The pinned value is written as it is given, when the machine it makes is one a real Windows machine can be (see below); otherwise it is refused.
2. **The fields drawn for it read it.** Pin `gpu.renderer`, and the device and the thread count are drawn for that renderer.
3. **Fields drawn together stay one fact.** The screen is one draw of width, height and scale, and the GPU one draw of vendor and renderer. A pin of one part keeps the options of the core's table that agree with it and draws among them. When none agrees, the `ValueError` names the keys to pin together, and with all of them pinned any value is taken.

A value you write is never drawn again, so a pin can be a rare machine: a small disk, a taskbar that hides, an unusual screen. What it cannot be is a machine no real Windows machine is. That is checked when the session is built: the core holds a list of invariants, each with its source in `invisible_core/_invariants.py` (the vendor is its renderer's, the renderer is a GPU's and not a software rasterizer, the device is one Firefox shows for that renderer, the thread count is even and one of the processors of the GPU's family, the scale is one Windows offers on that screen, the work area ends at the taskbar of Windows 11 or is the whole screen, the four codecs are on, WebGL asks for 4 MSAA samples, touch points, touch events and `any-pointer` tell one story, the render-noise seed is one measured as clean, no site is in the history twice). A pin that breaks one is refused with a `ValueError` that names the pin and the invariant: `hardware.concurrency: 32` beside an integrated GPU whose processors stop at 8 threads is refused as breaking `family`.

**Rule of thumb:** pin the field the others depend on and let them follow, or pin the whole of what you describe.

## Full list of pinnable keys

Keys are dotted paths. All values are optional - an omitted key is drawn from the seed, or is its constant. A value of another type than the one listed is refused.

### `gpu.*`

| Key | Type | Example | Notes |
|-----|------|---------|-------|
| `gpu.vendor` | str | `"Google Inc. (NVIDIA)"` | Selects a persona by vendor. Combined with `gpu.renderer` both must match the same persona. |
| `gpu.renderer` | str | see below | Selects a persona by its Windows ANGLE string, the one WebGL reports as [`UNMASKED_RENDERER_WEBGL`](https://developer.mozilla.org/en-US/docs/Web/API/WEBGL_debug_renderer_info). |
| `gpu.device` | str | `"uhd630_2145"` | The real GPU behind the renderer, whose driver decisions the engine declares: a label of the core's device table. It has to be a device of the session's renderer, so pin it with `gpu.renderer`; a device of another renderer is refused when the session is built. Unpinned, it is drawn for the renderer, and the thread count for it. |

**A GPU pin SELECTS a persona, it does not set a string.** This is the one place
in this table where you are not free to invent a value, and the reason is that
the renderer string does not travel alone. Around 81 `getParameter` values, the
shader-precision formats and the whole extension list belong to the same GPU, and
a detector cross-checks the name against them - a name over another card's
parameters is the mismatch that scores ~0.70 on a commercial checker. So the
engine ships a pool of validated personas, each one a complete and coherent set,
and a pin picks one of them.

Two consequences:

- **A renderer or vendor the pool cannot present is REFUSED**, with a
  `ValueError` that names the values that are available. It is not silently
  ignored. Up to 2026-09-15 it was: a pin for an RTX 4090 set the label on the
  profile object and left the browser reporting the seed's own GPU, so
  `InvisiblePlaywright(pin={"gpu.renderer": ...})` returned a profile that
  disagreed with the page. Do not hard-code the valid strings from this page -
  read them off the exception, which is generated from the pool itself.
- **A GPU pin conditions the rest of the profile.** The device and
  the thread count are drawn for the pinned persona, so you cannot end up with
  an integrated GPU behind a thread count none of its processors has. The
  [storage quota](hardware-concurrency-device-memory.md) is the same constant
  for every persona.

### `screen.*`

`screen.avail_width` and `screen.avail_height` left this table on 2026-09-15
because the engine derives the available rect from
`width`, `height` and `taskbar_px`, and none of the three avail values is
emitted, so pinning one moved a label on the profile and nothing a page can
read. Pin `screen.width`, `screen.height` and `screen.taskbar_px`; availWidth
and availHeight follow from them, which is what keeps two properties of one
window from disagreeing.

`screen.tier` was in this table until the same day and is not a knob: it is
the core's own label for the screen it drew, derived from the width and the
height, and it emitted no preference. It is still on the profile as one. Pin
`screen.width` and `screen.height` to choose a screen.

`screen.width`, `screen.height` and `screen.dpr` are drawn together, as one
screen of the core's table. A pin of one or two of them keeps the screens that
agree and draws among those; a size or a scale the table does not have, such as
`screen.dpr: 2.0`, is pinned with the other two.

`codec.webspeech_synth` left the table the same day, and left the profile with
it. `media.webspeech.synth.enabled` is emitted as a constant `true`, which is
what retail Firefox does on desktop; the sampled field only ever made the
profile disagree with the browser, on about 12% of seeds.


| Key | Type | Example |
|-----|------|---------|
| `screen.width` | int | `2560` |
| `screen.height` | int | `1440` |
| `screen.dpr` | float | `1.0`, `1.25`, `1.5`, `2.0` |
| `screen.color_depth` | int | `24` | `screen.colorDepth` and `screen.pixelDepth`. Declared rather than read off the panel: the engine only returned a fixed 24 when resistFingerprinting was on, which we do not turn on because it is itself a tell, so before this it reported the real display - 30 on a wide-gamut monitor, and a persona claiming an office laptop with a 30-bit panel is a contradiction a page can read. |
| `screen.refresh_hz` | int | `60`, `144` | The monitor's refresh rate, which is the cadence of `requestAnimationFrame`: a page reads it from the gap between two frame timestamps. Without it the engine follows the host's display, so one persona answered about 120 on one machine and 58 on another. Not sampled: 60 is what an office laptop or monitor runs at, and a 144 Hz persona is one pin away. |

### The viewport and a pinned screen

`viewport=` is a constraint of the launch, as `pin=` is: `InvisiblePlaywright(viewport={"width": 1280, "height": 720})`
(and the same with `profile_dir=`, whose persistent context takes it too). The core uses it to choose the screen, and a
pinned screen is one the viewport has to fit. The
usable area of a screen is its work area (the height minus the taskbar) minus the
browser's own interface, in CSS pixels: a pinned 1366x768 screen at 100% has 1366x635.

- `InvisiblePlaywright(viewport=..., pin={"screen.width": ..., ...})` is refused when the
  pinned screen cannot hold that viewport, the same way a pin that breaks an invariant is.
- Without a launch viewport, `new_context(viewport=...)`, `new_page(viewport=...)` and
  `page.set_viewport_size(...)` are refused when the size does not fit the usable area of
  the screen the seed (or the pin) declares. The error names that screen and the area.
  Pin a larger screen (`screen.width`, `screen.height`, `screen.dpr` together) to hold a
  larger viewport.

### `hardware.*`

| Key | Type | Example | Notes |
|-----|------|---------|-------|
| `hardware.concurrency` | int | `16` | [`navigator.hardwareConcurrency`](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/hardwareConcurrency). Unpinned, it is a thread count of the family of processors the device comes with. A pin must be an even count of at least 2 and, beside an integrated GPU, a thread count of a processor of its family; another count is refused. |
| `hardware.storage_quota_mb` | int | `10240` | `navigator.storage.estimate().quota / 1024**2`. Unpinned, it is the 10 GiB group cap Firefox gives on a disk of 100 GiB or more. A pin may be less, as on a small disk, but must be at least 10 and at most 10240; another value is refused. |
| `hardware.disk_capacity_kib` | int | from the disk drawn | The size of the volume that holds the profile, in KiB: every storage limit of Firefox starts from it. Unpinned, it is the volume of a disk of a size that is sold, drawn from the seed; with `hardware.storage_quota_mb` pinned under `10240`, it is ten times that quota. Pinned alone, the quota is derived from it: a tenth, at most `10240` MB. Pinned together with `hardware.storage_quota_mb`, both must give the same quota, or the pin is refused. |
| `hardware.max_touch_points` | int | `0` | `navigator.maxTouchPoints`. `0` is what a desktop without a touchscreen reports, which is what the personas claim; it was a constant compiled into the binary until 2026-08-08, correct but not inspectable and not overridable. `new_context(has_touch=True)` is refused while it is `0`. |
| `hardware.platform_authenticator` | bool | `True` | What [`PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()`](https://developer.mozilla.org/en-US/docs/Web/API/PublicKeyCredential/isUserVerifyingPlatformAuthenticatorAvailable_static) answers: Windows Hello set up on the machine. Unpinned, it is drawn from the seed with the share of Windows devices that have it, by Windows generation. |
| `hardware.uvpaa_first_ms` | int | from the measured times | How long the first of those calls of a session takes, in ms: the engine waits as long before it answers. `0`, no wait, without Windows Hello. |
| `hardware.uvpaa_ms` | 16 ints | from the measured times | The times of the later calls, in ms, one of them at random at each call; empty without Windows Hello. Unpinned, sixteen draws from the measured times. |
| `hardware.speech_available_first_ms` | int | from the measured times | How long the first [`SpeechRecognition.available({processLocally: true})`](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/available_static) of a browser takes, in ms, in a context with a proxy of its own, where the engine answers it: it waits as long before it answers. |
| `hardware.speech_available_ms` | 16 ints | from the measured times | The times of the later calls, in ms, one of them at random at each call. Unpinned, sixteen draws from the measured times. |
| `hardware.voices` | str | *(the session language's voices)* | The speechSynthesis voice list, as the engine parses it: `name\|lang\|default\|localService`, comma separated. Unpinned, it follows the session's first language: English gives the English (United States) set, Italian the set of a Windows with English UI and Italian added, as measured on one; a language without a measured set keeps the English one, because a table has to be measured on a real install, not invented. A pin wins over the table. |
| `hardware.fake_media_devices` | bool | `True` | One fake audio input and one fake video input on every host, so `enumerateDevices` does not report the machine's real hardware. Measured in a secure context (about:blank is not one, and measuring there made the two hosts look like they agreed because both returned nothing): Linux enumerated 0 real devices and Windows 2. |
| `hardware.media_enumeration_ms` | int | `412` | How long the first `navigator.mediaDevices.enumerateDevices()` of a session takes, in ms. With `fake_media_devices` the engine no longer asks the host's audio stack for its speakers, whose time it was (15-40 ms on Linux, about 300 on Windows), and answers after this long on every host; later calls are fast, as in Firefox. Drawn from the seed between 240 and 640, the range retail Windows Firefox took on one machine in two states. Ignored with real devices. Needs firefox-45. |
| `hardware.storage_enabled` | bool | `True` | Whether cookies, localStorage, sessionStorage and indexedDB all work. One field for four booleans because Gecko exposes them through two levers, not four. They used to be true because nobody touched `network.cookie.cookieBehavior` or `dom.storage.enabled`, i.e. because the upstream defaults happened to be right. |
| `hardware.reduced_motion` | bool | `False` | `prefers-reduced-motion`: Windows' "Show animations" off. A content-exposed media feature that read the HOST through different code on each platform; Firefox reads the generic pref before the native path. |
| `hardware.reduced_transparency` | bool | `False` | `prefers-reduced-transparency`: Windows' "Transparency effects" off. Same reading. |
| `hardware.inverted_colors` | bool | `False` | `inverted-colors`. Same reading. |
| `hardware.accessibility_theme` | bool | `False` | The Windows high-contrast theme: it governs `forced-colors` and `prefers-contrast`. Same reading. |
| `screen.taskbar_px` | int | `48`, `0` | The height of the taskbar in CSS pixels. `48` is the taskbar of Windows 11, the same at every display scale, so `availHeight` is `height` less 48 CSS pixels; `0` is a taskbar set to hide, and the work area is the whole screen. Any other value is refused: no Windows 11 taskbar has another height. |

The window around the page is not a pin: since 0.29.0 (core 38) it is a frame measured on Windows Firefox at each display scale, so `outerWidth`, `screenX` and `mozInnerScreenY` follow `screen.dpr`, which takes 1, 1.25, 1.5 or 2. A maximized window answers `screenX` -8 and is 16 wider than the work area at 100%, and a popup answers its own frame. The keys `screen.chrome_w`, `screen.chrome_h`, `screen.window_x` and `screen.window_y` are gone.

### `audio.*`

Not sampled: every persona has one output, 48 kHz, 20 ms and stereo, until the
share of Windows outputs is measured. Another output is a pin.

| Key | Type | Example | Notes |
|-----|------|---------|-------|
| `audio.sample_rate` | int | `48000`, `44100` | `AudioContext.sampleRate`. |
| `audio.output_latency_ms` | int | `22`, `32`, `42` | `AudioContext.outputLatency * 1000`. |
| `audio.max_channel_count` | int | `2`, `6`, `8` | `AudioDestinationNode.maxChannelCount`. |
| `audio.start_delay_min_ms` | int | `137` | Lower bound of the time the first audio stream takes to start, in milliseconds. |
| `audio.start_delay_max_ms` | int | `552` | Upper bound of the same time. |

### `codec.*` (booleans)

Not sampled: the four are on in every Firefox on Windows. A pin of `true` is the value itself; a pin of `false` is refused.

| Key | Effect |
|-----|--------|
| `codec.av1_enabled` | `true` -> `canPlayType('video/av01')` returns `"probably"`. AV1 is always on in Firefox. |
| `codec.webm_encoder_enabled` | `MediaRecorder` advertises WebM support. The WebM encoder is always on in Firefox. |
| `codec.mediasource_webm` | `MediaSource.isTypeSupported('video/webm')`. |
| `codec.mediasource_mp4` | `MediaSource.isTypeSupported('video/mp4')`. |

### `webgl.*`

| Key | Type | Example | Notes |
|-----|------|---------|-------|
| `webgl.render_noise_seed` | int | `9` | The seed of the WebGL noise, computed in the shaders; no byte changes when a canvas is read. From 1 to 2^31 - 1; `0` (the engine reads it as spoofing off) is refused. |

`webgl.msaa_samples` is not a pin. It was one until 2026-09-15,
and pinning it did nothing on Windows: the emitted sample count is held at 4 so
`gl.SAMPLES` is constant across sessions, because a varying count changes the
WebGL parameters hash even when the renderer does not. Honouring the pin on Linux
alone is what made the two builds emit different counts for the same seed - seven
of eight measured seeds. Both emit 4 now, so a pin has nothing left to move, and
the key refuses rather than looking like it worked.

### `font.*`

The Windows **system-font surface**: what a page reads from `font: menu` and the
other CSS system-font keywords, plus the default monospace size. Not the font
*list* - see the note about `fonts` below, which is a different thing that went
away for a different reason.

These are **not sampled**. Every Windows machine
answers Segoe UI at 12px, so varying them per profile would manufacture a
diversity that does not exist in the population being imitated - the variation
would be the signal. They are pinnable for A/B work, not for realism.

| Key | Type | Example | Notes |
|-----|------|---------|-------|
| `font.ui_family` | str | `"Segoe UI"` | Family behind `font: menu` and `font: caption`. The form-control fonts take `font.dialog_family`. |
| `font.dialog_family` | str | `"MS Shell Dlg 2"` | The family of the form-control fonts, `-moz-button`, `-moz-field` and `-moz-list`, which is not the shell font: Windows Firefox builds them from the message font under the name "MS Shell Dlg 2", and a page reads it with one `getComputedStyle(input).fontFamily`. |
| `font.ui_size` | str | `"12"` | **A string, not an int.** Gecko reads this pref through `Preferences::GetFloat`, which parses the value from its text form; an int is not rejected, it is ignored, and the UI silently falls back to 16px. |
| `font.monospace_size` | int | `13` | Default monospace size. Firefox ships 13 on Windows and 12 in its Unix block, and the gap is directly readable as the width of the `monospace` generic at the default size. |
| `font.alpha_ladder` | tuple of int | `(0, 18, 35, ..., 255)` | The distinct alpha levels a Windows rasteriser leaves on an antialiased glyph edge, ascending, first `0` and last `255` so a fully transparent or fully opaque pixel never moves. The engine snaps the coverage of glyph edges onto these. An empty tuple disables the snap. The engine uses these levels only on Linux, so the pin is taken only there: on Windows DirectWrite draws the edges and pinning it raises `ValueError`. |
| `font.manifest` | str | *(the bundled manifest)* | The whole font manifest the engine parses: families, per-face vertical metrics, the alias table, the coverage ladder and the per-script fallback lists. Pin it to hand the engine a different font surface without rebuilding it. An empty string tells the engine to use the copy in its own directory. |
| `font.cleartype_gamma` | int | `2200` | DirectWrite's text gamma, x1000. One of six values the engine used to read from `IDWriteRenderingParams`, i.e. from the machine's own ClearType settings, which differ per monitor and per user. |
| `font.cleartype_contrast` | int | `100` | Enhanced contrast level, x100. |
| `font.cleartype_level` | int | `100` | ClearType level, x100. |
| `font.cleartype_pixel_structure` | int | `1` | Subpixel geometry: 0 flat, 1 RGB, 2 BGR. |
| `font.cleartype_rendering_mode` | int | `5` | DirectWrite rendering mode. |
| `font.freetype_gamma` | int | `220` | The FreeType equivalent of `cleartype_gamma`, x100. Declared so the Linux build rasterises with Windows' curve instead of Skia's linear default. |
| `font.freetype_contrast` | int | `100` | The FreeType equivalent of `cleartype_contrast`, x100. |
| `font.system_text_quality` | int | `5` | The text quality the engine would otherwise ask the host for: `0` none, `4` standard antialiasing, `5` ClearType. It decides whether the ClearType parameters above apply at all, so on a machine with ClearType off (an RDP session, a VM, a Server) the same binary would draw different text from the same declaration. Declared, never asked of the machine. Any other value is refused. |

### `desktop.*`

The Windows desktop settings a page can read, declared instead of asked of the
machine. Each one is a value whose engine default either reads the host or
differs between Windows and Linux, so without it the same persona answered
with the machine it ran on. The defaults are a Windows 11 desktop at its
defaults, and they are not sampled.

| Key | Type | Default | Notes |
|-----|------|---------|-------|
| `desktop.text_scale` | int | `100` | Windows' "Text size" slider, in percent. It multiplies the device pixel ratio, so `100` is the value that leaves `screen.dpr` the one number for it. |
| `desktop.overlay_scrollbars` | bool | `True` | Windows 11's "Automatically hide scroll bars": scrollbars draw over the content, so a scrolling box loses no width (`offsetWidth - clientWidth` is 0). Off, they take `desktop.scrollbar_size`. |
| `desktop.scrollbar_style` | int | `5` | How scrollbars are drawn: 5 Windows 11, 4 Windows 10, 2 GTK. |
| `desktop.scrollbar_size` | int | `17` | The width a scrollbar takes when it is not an overlay, at 96 dpi. |
| `desktop.drag_threshold` | int | `3` | How far the pointer moves before `dragstart`. |
| `desktop.scroll_to_click` | bool | `False` | A click in a scrollbar's track jumps there instead of paging. |
| `desktop.document_colors` | int | `0` | When the page's colours give way to the system's: `0`, the Windows default, only under a high-contrast theme. |
| `desktop.select_styling` | bool | `True` | A page may style a `<select>`'s popup, as on Windows. |
| `desktop.word_select_eats_space` | bool | `True` | A double click selects the word and the space after it, as on Windows; a page reads it with `getSelection()` after a real double click. |
| `desktop.os_client_certs` | bool | `False` | Whether the operating system's personal certificates answer a server that asks for one. Off: the persona has none. |
| `desktop.theme_accent` | bool | `False` | Whether the page-visible `AccentColor` follows the desktop theme's accent; on Windows it does not. |
| `desktop.hour_cycle` | int | `0` | The clock format, `0` meaning the locale decides, as on Windows; otherwise the host's 12/24-hour setting changes every `toLocaleTimeString()`. |
| `desktop.select_on_focus` | bool | `True` | Tabbing into a pre-filled field selects all of it, as on Windows. |
| `desktop.palette` | str | *(the Windows palette)* | The system colours, light and dark, as `ui.<name>\|<light>\|<dark>` records, one per line, the dark part empty where the scheme does not move it. Every persona carries both schemes; `dark_theme` says which one it uses. |

### Top-level

| Key | Type | Example | Notes |
|-----|------|---------|-------|
| `dark_theme` | bool | `False` | [`prefers-color-scheme: dark`](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-color-scheme). Not sampled: every persona is light, the Windows default, until the share of dark desktops is measured. A dark persona is one pin away. |
| `branding` | str | `"official"`, `"unofficial"`, `"C:/brand/branding.zip"` | The branding a page can read at `chrome://branding/content/` and `resource://usercontext-content/branding/`: the about dialog's stylesheet, the wordmarks' boxes, the logos' sizes. `"official"` (the default) is the retail Firefox's files, `"unofficial"` those of a build without the trademark, and an absolute path is a zip archive of your own holding exactly the same 16 file names at its root; anything else raises when the profile is built. An archive and not a folder because the engine serves it the way Firefox serves its own branding, from inside an archive: served from a folder, a page could tell the difference. The engine keeps no copy of its own. Needs firefox-48. |

`dark_theme` and `branding` are the ONLY top-level keys. Anything else raises
`ValueError: pin '...': no field has this key`, followed by the keys a pin may
name.

**`fonts` is not one of them, and no longer exists as an axis.** This table used
to list a per-profile font allowlist ("the sampler usually picks 14-24 system
fonts"). Passing it raises. The engine stopped varying fonts per profile when it
moved to a bundled font list: the exposed set is now the same 68 families on
every install and every OS, built from files the browser carries rather than
enumerated from the host, and the release gate asserts they are identical across
all five build legs with zero host fonts leaking. Varying it per profile would
put back the entropy the bundle exists to remove - so the right pin for fonts is
no pin.

**`browsing_history` is a profile field but is not pinnable either.** It is
generated from the seed (around 20 entries of `{name, category, cookie_profile}`),
so a fixed seed already fixes it. Read it back off the profile; do not pass it.

**`windows_version` is a profile field but is not pinnable either.** It is the
Windows version a page can read from the system, written `10.0.<build>.<ubr>`.
The seed draws it from how often each (build, UBR) pair appears among real
Firefox installs on Windows 11, as counted in Mozilla's crash reports. No pref
reads it (the browser gets it through environment variables), so a pin of it is
refused. A fixed seed already fixes it. Read it back off the profile; do not
pass it.

## Reading the chosen values back

Every drawn (or pinned) value lands in a `zoom.stealth.*` pref inside the browser. Open `about:config` in a launched invisible_playwright session and filter for `zoom.stealth` to see the exact values in effect.

Alternatively, inspect the instance before the `with` block exits:

```python
sf = InvisiblePlaywright(seed=42)
with sf as browser:
    # sf.seed is set; the full profile is in browser's prefs
    ...
```

## Common patterns

### Mimic a specific real device

Pin the whole visible tuple - GPU, screen, concurrency, audio:

```python
pin = {
    "gpu.vendor":   "Google Inc. (Intel)",
    "gpu.renderer": "ANGLE (Intel, Intel(R) HD Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)",
    "screen.width":  1920,
    "screen.height": 1080,
    "screen.dpr":    1.0,
    "hardware.concurrency": 8,
    "audio.sample_rate": 48000,
}
```

### Hold the real GPU, and let the rest follow

```python
pin = {
    "gpu.renderer": "ANGLE (Intel, Intel(R) HD Graphics 400 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    "gpu.device": "uhd630_2145",
}
# the vendor comes with the renderer; the thread count is drawn among those of the
# processors with a UHD 630; the screen is drawn on its own.
```

## Short answers to the questions that lead here

**What can I pin?** Fields of the generated fingerprint, so specific values stay fixed
while everything else stays derived from the seed.

**Why pin instead of just choosing a seed?** A seed gives you one whole machine.
Pinning lets you hold one attribute steady, a GPU model or a screen size for example,
while the rest still varies.

**Can I pin anything I like?** No. A field that no preference carries, such as
`screen.avail_width`, is refused, and so is a GPU the pool cannot present. What you can pin is
taken as you give it, so a combination that does not occur on real hardware is yours
to avoid.

**Does pinning make me easier to identify?** It can. Every value you fix is a value you
share with every other session that fixed it the same way, so pin the minimum you
actually need.

**What happens when I upgrade?** The rest of the profile can move with the engine while
pinned fields stay put. Keep a note of what you pinned and why, or a future mismatch is
hard to explain.

**See also:** [giving an agent a reproducible browser identity via `seed`](reproducible-agent-browser-identity-seed.md),
[what the WebGL renderer strings mean](webgl-renderer-strings.md), [hardwareConcurrency,
deviceMemory and storage quota](hardware-concurrency-device-memory.md), and
[why fonts are bundled rather than sampled per profile](bundled-fonts-cross-platform.md).
