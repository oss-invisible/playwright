"""The pref of the settled fallback of the fonts, for every comparison that reads a text as soon as a page draws it (tests/ and scripts/ci_host_gate.py).

``gfx.font_rendering.fallback.async`` is true in stock Firefox (modules/libpref/init/StaticPrefList.yaml) and ours keeps it. In a content process a fallback search over a family
whose character map is not loaded yet skips it and starts the loading of the maps (gfx/thebes/gfxTextRun.cpp:3115-3118, gfx/thebes/gfxPlatformFontList.cpp:1487-1490); the parent
loads one family per idle slice (LoadCmapsRunnable, gfxPlatformFontList.cpp:1580-1650) and at the end NotifyUpdatedFonts (dom/ipc/ContentParent.cpp:5261) rebuilds the list and the
text reflows. A read just after the load can fall before that end, so two launches of one browser can give other bytes.

False is the settled state, the one every page reaches after the reflow: the same search without the deferral, over families that are initialized. It is given to BOTH browsers of a
comparison with stock, and to ours where a test reads only ours.
"""
SETTLED_FALLBACK = {"gfx.font_rendering.fallback.async": False}
