const assert = require("node:assert/strict")
const test = require("node:test")
const { cleanColumnKey } = require("../lib/api.ts")

test("column keys preserve the original header when removing the position suffix", () => {
  assert.equal(cleanColumnKey("Amount (column 1)"), "Amount")
  assert.equal(cleanColumnKey("Amount  (column 1)"), "Amount ")
  assert.equal(cleanColumnKey("Amount\t (column 1)"), "Amount\t")
})
