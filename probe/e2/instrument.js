// A call counter at the entry of every function of the JavaScript files given, on the line where the function starts,
// so that no line moves. A count is told as <hash of the path after "juggler/">:<line of the parameters>, the form the
// profile's reader uses: no name leaves.
//   node instrument.js <manifest.json>      manifest: [[file, path after "juggler/"], ...]; the files are rewritten
'use strict';
const fs = require('fs');
const crypto = require('crypto');
const ts = require('typescript');

const short = text => crypto.createHash('sha1').update(text, 'utf8').digest('hex').slice(0, 8);

function instrumented(text, path) {
  const source = ts.createSourceFile('a.js', text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  if (source.parseDiagnostics.length)
    throw new Error('a file does not parse');
  const edits = [];   // [position, text]
  let functions = 0;
  const walk = node => {
    if (ts.isFunctionLike(node) && node.body) {
      const key = JSON.stringify(short(path) + ':' + (source.getLineAndCharacterOfPosition(node.parameters.pos).line + 1));
      const count = `(globalThis.__e2n??={})[${key}]=((globalThis.__e2n??={})[${key}]|0)+1`;
      if (ts.isBlock(node.body)) {
        edits.push([node.body.getStart(source) + 1, count + ';']);
      } else {
        edits.push([node.body.getStart(source), `(${count},(`]);
        edits.push([node.body.end, '))']);
      }
      functions++;
    }
    ts.forEachChild(node, walk);
  };
  walk(source);
  // from the end, so that the positions before stay true; two edits at one place keep the order they were made in
  edits.map((edit, made) => [...edit, made]).sort((a, b) => b[0] - a[0] || b[2] - a[2])
      .forEach(([at, piece]) => { text = text.slice(0, at) + piece + text.slice(at); });
  if (ts.createSourceFile('b.js', text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS).parseDiagnostics.length)
    throw new Error('a file does not parse once counted');
  return {text, functions};
}

try {
  let functions = 0;
  for (const [file, path] of JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))) {
    const done = instrumented(fs.readFileSync(file, 'utf8'), path);
    fs.writeFileSync(file, done.text);
    functions += done.functions;
  }
  console.log(functions);
} catch (error) {
  console.log('failed: ' + error.constructor.name);    // nothing of a file may be printed
  process.exit(1);
}
