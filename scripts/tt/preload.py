"""TEMPORARY probe, never merged: copy the engine and make its Juggler load the content modules when each content process is born. Prints the copied binary."""
import os
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "round6b"))
from swap import entries

LINE = ('\nServices.ppmm.loadProcessScript("data:,if (Services.appinfo.processType === Services.appinfo.PROCESS_TYPE_CONTENT) '
        "ChromeUtils.importESModule('resource://gre/modules/juggler/JugglerFrameChild.sys.mjs');\", true);\n")


def main():
    binary, out = sys.argv[1:3]
    shutil.copytree(os.path.dirname(binary), out)
    path = os.path.join(out, "omni.ja")
    found = entries(path)
    done = 0
    with zipfile.ZipFile(path + ".new", "w", zipfile.ZIP_STORED) as new:
        for name, data in found:
            if name.endswith("juggler/components/Juggler.js"):
                anchor = b"\nlet browserStartupFinishedCallback;"
                assert data.count(anchor) == 1, name
                data = data.replace(anchor, LINE.encode() + anchor)
                done += 1
            new.writestr(name, data)
    assert done == 1
    os.replace(path + ".new", path)
    print(os.path.join(os.path.abspath(out), os.path.basename(binary)).replace("\\", "/"))


main()
