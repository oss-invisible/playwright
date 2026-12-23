"""Faults put on purpose to show that each test of the commands turns red. This branch is never merged."""


def install(server):
    from invisible_core import launch as core_launch  # noqa: F401
    from invisible_core.juggler.keyboard import Keyboard

    import invisible_core

    from .._pw._impl import _browser_type

    # 188: the answer of a dialog does not wait
    server["dialogs"].remaining_ms = lambda *args: 0.0

    # 302: the files of a chooser do not wait
    actions = server["Actions"]
    set_files = actions.set_input_files

    def files_at_once(self, *args, **kwargs):
        persona, self.typing_persona = self.typing_persona, None
        try:
            return set_files(self, *args, **kwargs)
        finally:
            self.typing_persona = persona

    actions.set_input_files = files_at_once

    # 332: one click() is two clicks
    frame = server["FrameDispatcher"]
    pointer = frame._pointer
    frame._pointer = lambda self, params: {**pointer(self, params), "clicks": 2}

    # 343: the text of the code of the program is rewritten
    as_script = server["_as_script"]
    server["_as_script"] = lambda expression: as_script(expression.replace("ARG", "XARG"))

    # 276: no Shift key event
    emit = Keyboard._emit
    Keyboard._emit = lambda self, params: None if params.get("key") == "Shift" else emit(self, params)

    # 168: a refused media feature is not named
    page = server["PageDispatcher"]

    def refused_without_a_name(self, params):
        if any(params.get(key) is not None for key in ("reducedMotion", "forcedColors", "contrast")):
            raise Exception("the media feature was refused")
        return emulate(self, params)

    emulate = page.op_emulate_media
    page.op_emulate_media = refused_without_a_name

    # 266: twice the frames asked for
    send = page.send

    def twice_the_rate(self, method, params=None, *args, **kwargs):
        if method == "Page.startScreencast":
            params = {**params, "fps": params["fps"] * 2}
        return send(self, method, params, *args, **kwargs)

    page.send = twice_the_rate

    # 279: a pref of None is written as the string
    to_params = _browser_type.locals_to_params

    def keeps_none(args):
        out = to_params(args)
        prefs = args.get("firefoxUserPrefs")
        if prefs:
            out["firefoxUserPrefs"] = {key: "None" if value is None else value for key, value in prefs.items()}
        return out

    _browser_type.locals_to_params = keeps_none

    # 474: a seed out of range or of another type is taken
    resolve = invisible_core.resolve_session_seed

    def any_seed(seed, profile_dir):
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2 ** 31):
            seed = None
        return resolve(seed, profile_dir)

    invisible_core.resolve_session_seed = any_seed
