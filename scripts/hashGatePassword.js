#!/usr/bin/env node
/**
 * Turn a site password into the scrypt hash Render stores.
 *
 *   node scripts/hashGatePassword.js
 *
 * Asks for the password twice (nothing is echoed), then prints ONLY the hash.
 * Paste the hash into Render as STOCKS_GATE_PASSWORD_HASH (family password)
 * or STOCKS_OWNER_PASSWORD_HASH (owner password). The password itself is
 * never written to disk, logged, or passed on the command line.
 */
const readline = require("readline");
const { hashPassword } = require("../lib/siteGate");

// One interface for both prompts, so piped input isn't lost between them.
const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: true });
rl._writeToOutput = function () {
  /* typed characters are never echoed; prompts are written directly */
};

// Queue lines as they arrive, so piped input isn't dropped between prompts.
const queued = [];
const waiting = [];
rl.on("line", (line) => {
  rl.output.write("\n");
  if (waiting.length) waiting.shift()(line);
  else queued.push(line);
});

function askHidden(question) {
  rl.output.write(question);
  if (queued.length) return Promise.resolve(queued.shift());
  return new Promise((resolve) => waiting.push(resolve));
}

(async () => {
  const first = await askHidden("Password: ");
  const second = await askHidden("Same password again: ");
  rl.close();
  if (!first) {
    console.error("Empty password. Nothing printed.");
    process.exit(1);
  }
  if (first !== second) {
    console.error("The two entries did not match. Nothing printed.");
    process.exit(1);
  }
  if (first.length < 12) {
    console.error("Use at least 12 characters. Nothing printed.");
    process.exit(1);
  }
  console.log(hashPassword(first));
})();
