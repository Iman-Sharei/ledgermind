// Self-check for the amount calculator. Run from web/: node --experimental-strip-types lib/calc.check.mjs
import assert from "node:assert/strict";

import { evalAmount, isSum } from "./calc.ts";

const cases = [
  ["1500", "1500"],
  ["1000+500", "1500"],
  ["1000 + 500 × 2", "2000"],
  ["(80+20)/4", "25"],
  ["3x450", "1350"],
  ["1200÷3", "400"],
  ["0.1+0.2", "0.3"],
  ["10/3", "3.33"],
  ["1,500+250", "1750"],
  ["12,5", "12.5"],
  ["100−30", "70"],
  ["", null],
  ["1+", null],
  ["5/0", null],
  ["(1+2", null],
  ["abc", null],
  ["alert(1)", null],
];
for (const [input, expected] of cases) assert.equal(evalAmount(input), expected, input);
assert.equal(isSum("1500"), false);
assert.equal(isSum("1000+500"), true);
assert.equal(isSum("100−30"), true);
console.log(`calc: ${cases.length} cases ok`);
