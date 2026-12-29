"""F563: a new profile starts with the OpenH264 and Widevine modules that the browser archive ships.

What a page reads on a first launch: four H.264 profiles each way from its first script, H.264 video that arrives over WebRTC, and
access to Widevine granted before Firefox has started an installation of its own (``media.gmp-<id>.lastInstallStart`` unset).
Without the modules, without the prefs that declare them, or without Widevine alone, Firefox installs what is missing itself:
the access waits for that installation, and its start is recorded.

Retail Firefox on Windows lists no H.264 for the first 18-21 s of a new profile: a comparison with it made in that window finds
H.264 on ours only.
"""
from __future__ import annotations

import pytest

import _marionette
from _stock_twin import Chrome

pytestmark = pytest.mark.e2e

ORIGIN = "https://media.test/"
MODULES = ["gmp-gmpopenh264", "gmp-widevinecdm"]

#: The capabilities are read by the first script of the page.
PAGE = """<!doctype html><meta charset=utf-8><body><script>
const h264 = kind => kind.getCapabilities('video').codecs.filter(codec => codec.mimeType === 'video/H264').length;
document.documentElement.dataset.h264 = [h264(RTCRtpSender), h264(RTCRtpReceiver)].join();
</script>"""

ACCESS_JS = """async () => {
  try {
    await navigator.requestMediaKeySystemAccess('com.widevine.alpha',
      [{initDataTypes: ['cenc'], videoCapabilities: [{contentType: 'video/mp4; codecs="avc1.42E01E"'}]}]);
    return 'granted';
  } catch (error) { return error.name; }
}"""

INSTALL_STARTED_JS = """
return JSON.stringify(arguments[0].map(id => Services.prefs.prefHasUserValue(`media.${id}.lastInstallStart`)));
"""

#: A moving canvas, sent over a loopback connection with H.264 as the only codec offered; the first painted frame marks the page.
#: The answers the codec of the connection.
CALL_JS = """async () => {
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [320, 240];
  const paint = canvas.getContext('2d');
  let n = 0;
  (function draw() { paint.fillStyle = n++ % 2 ? '#c00' : '#00c'; paint.fillRect(0, 0, 320, 240); requestAnimationFrame(draw); })();
  const video = document.body.appendChild(document.createElement('video'));
  video.muted = true;
  video.requestVideoFrameCallback(() => { document.documentElement.dataset.frame = 'painted'; });
  const sender = new RTCPeerConnection(), receiver = new RTCPeerConnection();
  receiver.ontrack = event => { video.srcObject = new MediaStream([event.track]); video.play(); };
  const described = async pc => {
    const gathered = new Promise(done => { pc.onicegatheringstatechange = () => pc.iceGatheringState === 'complete' && done(); });
    await pc.setLocalDescription();
    await gathered;
    return pc.localDescription;
  };
  const transceiver = sender.addTransceiver(canvas.captureStream(30).getVideoTracks()[0], {direction: 'sendonly'});
  transceiver.setCodecPreferences(RTCRtpReceiver.getCapabilities('video').codecs.filter(codec => codec.mimeType === 'video/H264'));
  await receiver.setRemoteDescription(await described(sender));
  await sender.setRemoteDescription(await described(receiver));
  return receiver.localDescription.sdp.match(/a=rtpmap:\\d+ (\\w+)\\/90000/)[1];
}"""


def test_a_new_profile_has_h264_and_widevine_from_the_browser_archive(firefox_binary, engine_at_least):
    engine_at_least("firefox-80")      # the first engine whose archive ships the modules
    from invisible_playwright import InvisiblePlaywright

    # Marionette is here to read two prefs no page can: the launch is otherwise a plain one, on a profile made for it.
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, **_marionette.launch()) as browser:
        page = browser.new_page()
        chrome = Chrome(page)
        try:
            page.route(ORIGIN, lambda route: route.fulfill(status=200, content_type="text/html", body=PAGE))
            page.goto(ORIGIN)
            assert page.get_attribute("html", "data-h264") == "4,4", "H.264 profiles (send, receive) read by the first script"

            assert page.evaluate(ACCESS_JS) == "granted"
            assert chrome.script(INSTALL_STARTED_JS, (MODULES,)) == [False, False], "Firefox started an installation of its own: %s" % MODULES

            assert page.evaluate(CALL_JS) == "H264"
            page.wait_for_selector("html[data-frame]", state="attached", timeout=60_000)
        finally:
            chrome.close()
