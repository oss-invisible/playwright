"""Pin parameter validation and propagation through the fingerprint generator."""
import pytest

from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs


def test_pin_screen_width_propagates_to_prefs():
    p = generate_profile(seed=42, pin={"screen.width": 2560, "screen.height": 1440, "screen.dpr": 1.0})
    prefs = translate_profile_to_prefs(p, timezone="America/New_York")
    assert prefs["zoom.stealth.screen.width"] == 2560
    assert prefs["zoom.stealth.screen.height"] == 1440


def test_pin_gpu_renderer_reaches_the_browser():
    """A pinned GPU has to reach the prefs, not just the profile object.

    The comment that used to sit here said "the prefs translation may suppress it
    on Windows for hash-coherence reasons", and that sentence is how a defect
    survived as a documented feature: the pin was suppressed on EVERY platform,
    because the prefs re-derived the persona from the seed and never looked at the
    profile. So this asserts the emitted pref, which is the only answer a page can
    read, and it pins a persona the pool can actually present - a free string is
    refused now, since the getParameter values travel with the name."""
    from invisible_core._webgl_personas import _gpu_pool
    from invisible_core import translate_profile_to_prefs
    target = _gpu_pool()[-1]
    p = generate_profile(seed=42, pin={"gpu.renderer": target["renderer"]})
    assert p.gpu.renderer == target["renderer"]
    prefs = translate_profile_to_prefs(p, timezone="America/New_York")
    assert prefs["zoom.stealth.webgl.renderer"] == target["renderer"]
    assert prefs["zoom.stealth.webgl.vendor"] == target["vendor"]


def test_pin_gpu_renderer_outside_the_pool_is_refused():
    """The other half: a name with no validated parameter set cannot be worn."""
    import pytest
    with pytest.raises(ValueError, match="no option of gpu_personas") as refused:
        generate_profile(seed=42,
                         pin={"gpu.renderer": "ANGLE (NVIDIA, NVIDIA GeForce RTX 4090 Direct3D11)"})
    assert "GeForce GTX 980" in str(refused.value)   # the message names the renderers that exist


def test_pin_hardware_concurrency_propagates():
    p = generate_profile(seed=42, pin={"hardware.concurrency": 16})
    assert p.hardware.concurrency == 16


def test_pin_audio_sample_rate_propagates():
    p = generate_profile(seed=42, pin={"audio.sample_rate": 48000})
    assert p.audio.sample_rate == 48000


def test_pin_unknown_key_raises():
    with pytest.raises(ValueError, match="no field has this key"):
        generate_profile(seed=42, pin={"nonexistent.field": 123})


def test_pin_unknown_group_raises():
    with pytest.raises(ValueError, match="no field has this key"):
        generate_profile(seed=42, pin={"madeup.field": "x"})


def test_pin_unknown_field_in_known_group_raises():
    with pytest.raises(ValueError, match="no field has this key"):
        generate_profile(seed=42, pin={"screen.not_a_real_field": 100})


def test_pin_key_without_dot_raises():
    """A flat key is a field of the profile itself, or it is refused."""
    with pytest.raises(ValueError, match="no field has this key"):
        generate_profile(seed=42, pin={"madeup": 1})


def test_pin_of_a_field_no_pref_reads_is_refused():
    """The GPU class is a label the core derives from the renderer: a pin of it could move nothing a page reads."""
    with pytest.raises(ValueError, match="no pref reads this field"):
        generate_profile(seed=42, pin={"gpu.class_tier": "low_end"})


def test_pin_top_level_dark_theme_accepted():
    p = generate_profile(seed=42, pin={"dark_theme": True})
    assert p.dark_theme is True


def test_pin_overrides_seed_value():
    """The same seed produces different output once a pin is applied. The screen is drawn as one, so a size the core's
    table does not have is pinned with its height and its scale."""
    natural = generate_profile(seed=42).screen
    pinned = generate_profile(seed=42, pin={"screen.width": natural.width + 100, "screen.height": natural.height,
                                            "screen.dpr": natural.dpr})
    assert pinned.screen.width == natural.width + 100
    assert pinned.screen.width != natural.width


def test_pin_of_one_part_of_a_screen_the_table_does_not_have_names_the_three_keys():
    natural = generate_profile(seed=42).screen
    with pytest.raises(ValueError, match="pin screen.width, screen.height, screen.dpr together"):
        generate_profile(seed=42, pin={"screen.width": natural.width + 100})


def test_pin_reproducibility_within_same_seed():
    a = generate_profile(seed=42, pin={"screen.width": 1920, "audio.sample_rate": 48000})
    b = generate_profile(seed=42, pin={"screen.width": 1920, "audio.sample_rate": 48000})
    assert a.screen.width == b.screen.width
    assert a.audio.sample_rate == b.audio.sample_rate
    assert a.gpu.renderer == b.gpu.renderer
