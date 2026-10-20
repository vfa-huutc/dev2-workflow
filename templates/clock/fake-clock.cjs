// dev2-workflow fake clock — preload into the app under test (LOCAL ONLY):
//   NODE_OPTIONS="--require <WS>/qa/fake-clock.cjs" QA_CLOCK_FILE=<WS>/qa/clock.json
// Tests write {"at": "<ISO>", "written": <real epoch ms>} (helpers/clock.ts setClock); the app's clock then reads
// at + (real now - written), so time keeps flowing from the chosen instant. No file / {} → real time.
// ponytail: patches the global Date only (moment/dayjs/new Date()/Date.now()); DB server clocks (GETDATE) are unaffected.
const fs = require('fs');
const RealDate = Date;
const file = process.env.QA_CLOCK_FILE;
let offset = 0;
let lastRaw = '';
function refresh() {
  try {
    const raw = fs.readFileSync(file, 'utf8');
    if (raw === lastRaw) return;
    lastRaw = raw;
    const { at, written } = raw.trim() ? JSON.parse(raw) : {};
    offset = at ? RealDate.parse(at) - written : 0;
  } catch {
    offset = 0;
  }
}
if (file) {
  refresh();
  setInterval(refresh, 100).unref();
  class FakeDate extends RealDate {
    constructor(...args) {
      if (args.length === 0) super(RealDate.now() + offset);
      else super(...args);
    }
    static now() {
      return RealDate.now() + offset;
    }
  }
  globalThis.Date = FakeDate;
}
