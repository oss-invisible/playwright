// The other end of the rounds of the quiet page: by Atomics on shared memory, or by messages where the page is not isolated.
onmessage = (event) => {
  if (!event.data.sab) { postMessage(event.data.n); return; }
  const sab = new Int32Array(event.data.sab);
  postMessage("ready");
  let last = 0;
  for (;;) {
    Atomics.wait(sab, 0, last);
    last = Atomics.load(sab, 0);
    Atomics.store(sab, 1, last);
  }
};
