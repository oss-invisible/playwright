/* Replaces resources/testharnessreport.js in the downloaded checkout: the top document of each test posts its results to the bank's collector. */
(function () {
  if (typeof window === "undefined") { return; }
  var send = window.fetch.bind(window);
  var stringify = JSON.stringify.bind(JSON);
  add_completion_callback(function (tests, harness) {
    if (window !== window.top) { return; }
    var rows = [];
    for (var i = 0; i < tests.length; i++) {
      rows.push([String(tests[i].name), tests[i].status, String(tests[i].message || "")]);
    }
    send("/_invpw/collect.py", { method: "POST", body: stringify({ url: location.href, harness: [harness.status, String(harness.message || "")], tests: rows }) });
  });
})();
