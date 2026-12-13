const results = [];

function outerWrite() {
  const calls = [];
  let require = (value) => calls.push(['original', value]);
  const other = (value) => calls.push(['replacement', value]);
  const obj = { [require = other](require) {} };
  require('./owner.cjs');
  results.push({ name: 'object-computed-write', calls });
}

function outerClassWrite() {
  const calls = [];
  let require = (value) => calls.push(['original', value]);
  const other = (value) => calls.push(['replacement', value]);
  class Example { [require = other](require) {} }
  require('./owner.cjs');
  results.push({ name: 'class-computed-write', calls });
}

function bodyWriteControl() {
  const calls = [];
  let require = (value) => calls.push(['original', value]);
  const other = (value) => calls.push(['replacement', value]);
  const obj = { method(require) { require = other; } };
  obj.method(require);
  require('./owner.cjs');
  results.push({ name: 'object-body-write-control', calls });
}

function outerRead() {
  const calls = [];
  const require = (value) => calls.push(['outer', value]);
  const obj = { [require('./owner.cjs')](require) {} };
  results.push({ name: 'object-computed-read', calls });
}

function outerEval() {
  const calls = [];
  var require = (value) => calls.push(['original', value]);
  const other = (value) => calls.push(['replacement', value]);
  const obj = { [eval('require = other')](eval) {} };
  require('./owner.cjs');
  results.push({ name: 'object-computed-eval', calls });
}

outerWrite();
outerClassWrite();
bodyWriteControl();
outerRead();
outerEval();
process.stdout.write(JSON.stringify({ node: process.version, observations: results }, null, 2) + '\n');
