/* Replaces resources/testharnessreport.js in the downloaded checkout: the top document of each test posts its results to the bank's collector. */
(function () {
  if (typeof window === "undefined") { return; }
  var send = window.fetch.bind(window);
  var stringify = JSON.stringify.bind(JSON);
  var media = {};
  ["loadstart", "loadedmetadata", "loadeddata", "progress", "suspend", "stalled", "canplaythrough", "seeked", "error"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      var v = event.target;
      if (!v || !v.buffered) { return; }
      var end = v.buffered.length ? v.buffered.end(v.buffered.length - 1) : 0;
      var row = [Math.round(performance.now()), Math.round(end * 100) / 100, v.readyState, v.networkState];
      if (name === "progress") { media.lastProgress = row; } else if (!(name in media)) { media[name] = row; }
      if (!media.full && v.duration && end >= v.duration - 0.05) { media.full = row; media.duration = v.duration; }
    }, true);
  });
  add_completion_callback(function (tests, harness) {
    if (window !== window.top) { return; }
    var rows = [];
    for (var i = 0; i < tests.length; i++) {
      rows.push([String(tests[i].name), tests[i].status, String(tests[i].message || "")]);
    }
    send("/_invpw/collect.py", { method: "POST", body: stringify({ url: location.href, harness: [harness.status, String(harness.message || "")], tests: rows, media: media }) });
  });
})();
