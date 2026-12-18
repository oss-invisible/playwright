"use strict";
// The dedicated worker of case C: it answers the page that opened it with one reading of the time zone each time it is asked.
const cached = new Intl.DateTimeFormat();
function read() {
  const d = new Date();
  return { offset: d.getTimezoneOffset(), tz: new Intl.DateTimeFormat().resolvedOptions().timeZone, str: d.toString(), epoch0: new Date(0).toString(),
           cached_tz: cached.resolvedOptions().timeZone, cached_fmt: cached.format(0) };
}
onmessage = (e) => {
  const ask = e.data || {};
  postMessage(Object.assign({ ev: "tz", ctx: "worker", t: Date.now(), round: ask.round, why: ask.why }, read()));
};
postMessage({ ev: "worker_ready", ctx: "worker", t: Date.now() });
