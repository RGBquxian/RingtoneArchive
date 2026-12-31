'use strict';

async function main() {
  let passed = 0, failed = 0;
  for (const suite of ['search', 'subpackage', 'export', 'backup', 'access', 'pwa', 'playback']) {
    const tests = Object.entries(require('./' + suite + '.test.js'));
    if (!tests.length) throw Error('Empty test suite: ' + suite);
    for (const [name, test] of tests) {
      try {
        await test();
        console.log('PASS', name);
        passed++;
      } catch (error) {
        console.error('FAIL', name, error);
        failed++;
      }
    }
  }
  console.log('Frontend: ' + passed + ' passed, ' + failed + ' failed');
  if (failed) process.exitCode = 1;
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
