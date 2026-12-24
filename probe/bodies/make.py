import pathlib
d = pathlib.Path(__file__).parent / 'juggler' / 'tests'
s = (d / 'response_bodies_are_held_on_disk_not_in_the_js_heap.test.mjs').read_text(encoding='utf-8')
start = s.index("  const ids = [];\n")
end = s.index("  // The bytes are all there")
body = """  const spaces = () => Object.fromEntries(v8.getHeapSpaceStatistics().map(x => [x.space_name, x.space_used_size]));
  const snap = () => ({ ...spaces(), external: process.memoryUsage().external, code: v8.getHeapCodeStatistics().code_and_metadata_size + v8.getHeapCodeStatistics().bytecode_and_metadata_size });
  const ids = [];
  let previous = snap(), last = before;
  for (let batch = 0; batch < 4; batch++) {
    for (let i = 0; i < BODIES; i++) {
      ids.push(respond(page, `body-${batch}-${i}`, Buffer.alloc(CHUNK, i + 10).toString('latin1'), batch ? 4 : CHUNKS_PER_BODY));
      await io.whenIdle();
      forgetTheChunksOfTheFake();
    }
    const now = await held();
    const s2 = snap();
    const delta = Object.entries(s2).map(([k, v]) => [k, Math.round((v - previous[k]) / KiB)]).filter(([, v]) => v).map(([k, v]) => `${k}=${v}`).join(' ');
    console.log(`PROBE batch ${batch} (${batch ? 4 : CHUNKS_PER_BODY} chunks a body) growth ${Math.round((now - last) / KiB)} KiB: ${delta}`);
    last = now; previous = s2;
    if (process.env.PROBE_SNAP && batch === 0) v8.writeHeapSnapshot(process.env.PROBE_SNAP + '-after.heapsnapshot');
  }
"""
s = s[:start] + body + s[end:s.index("  // The bytes are all there") ] * 0 + "});\n"
s = s.replace("  const before = await held();\n", "  const before = await held();\n  if (process.env.PROBE_SNAP) v8.writeHeapSnapshot(process.env.PROBE_SNAP + '-before.heapsnapshot');\n")
(d / 'zz_probe.test.mjs').write_text(s, encoding='utf-8', newline='\n')
