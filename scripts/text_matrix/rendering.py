"""What Windows says about drawing text on this machine: DirectWrite's default and monitor rendering params, the font smoothing settings of
SystemParametersInfo and the per-display values of WPF's Avalon.Graphics key."""
from __future__ import annotations

import ctypes
import uuid


def _method(obj, index, restype, *argtypes):
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])


def _params(obj) -> dict:
    """IDWriteRenderingParams: GetGamma, GetEnhancedContrast, GetClearTypeLevel, GetPixelGeometry, GetRenderingMode (slots 3 to 7)."""
    names = (("gamma", ctypes.c_float), ("enhancedContrast", ctypes.c_float), ("clearTypeLevel", ctypes.c_float),
             ("pixelGeometry", ctypes.c_int), ("renderingMode", ctypes.c_int))
    return {name: _method(obj, slot, kind)(obj) for slot, (name, kind) in enumerate(names, 3)}


def directwrite() -> dict:
    from ctypes import wintypes

    dwrite = ctypes.WinDLL("dwrite")
    user32 = ctypes.WinDLL("user32")
    iid = ctypes.create_string_buffer(uuid.UUID("b859ee5a-d838-4b5b-a2e8-1adc7d93db48").bytes_le, 16)
    factory = ctypes.c_void_p()
    hr = dwrite.DWriteCreateFactory(0, iid, ctypes.byref(factory))
    if hr:
        return {"error": "DWriteCreateFactory %08x" % (hr & 0xFFFFFFFF)}
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    monitor = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)
    out = {}
    for name, slot, argument in (("default", 10, None), ("primaryMonitor", 11, monitor)):
        result = ctypes.c_void_p()
        argtypes = [ctypes.POINTER(ctypes.c_void_p)] if argument is None else [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        args = [ctypes.byref(result)] if argument is None else [argument, ctypes.byref(result)]
        hr = _method(factory, slot, ctypes.c_long, *argtypes)(factory, *args)
        out[name] = {"error": "%08x" % (hr & 0xFFFFFFFF)} if hr else _params(result)
    return out


def smoothing() -> dict:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    out = {}
    for name, action, kind in (("FONTSMOOTHING", 0x004A, wintypes.BOOL), ("FONTSMOOTHINGTYPE", 0x200A, wintypes.UINT),
                               ("FONTSMOOTHINGCONTRAST", 0x200C, wintypes.UINT), ("FONTSMOOTHINGORIENTATION", 0x2012, wintypes.UINT)):
        value = kind()
        out[name] = value.value if user32.SystemParametersInfoW(action, 0, ctypes.byref(value), 0) else None
    return out


def avalon() -> dict:
    import winreg

    out = {}
    for hive, label in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        base = r"SOFTWARE\Microsoft\Avalon.Graphics"
        try:
            with winreg.OpenKey(hive, base) as key:
                displays = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
        except OSError:
            out[label] = None
            continue
        out[label] = {}
        for display in displays:
            with winreg.OpenKey(hive, base + "\\" + display) as key:
                values = [winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1])]
            out[label][display] = {name: value if isinstance(value, (int, str)) else repr(value) for name, value, _ in values}
    return out


def read() -> dict:
    return {"directwrite": directwrite(), "smoothing": smoothing(), "avalon": avalon()}
