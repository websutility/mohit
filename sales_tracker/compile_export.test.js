const assert = require("assert");
const { compileText, detectMonthFirst } = require("./compile_export");

const phoneChat = `
[9/15/26, 9:00:00 AM] Avinash Dutta Sales Manager Webs Utility: hello
[9/15/26, 9:01:00 AM] +965 9672 6622: yes
[9/15/26, 9:02:00 AM] +965 9672 6622: send the link
[9/15/26, 9:03:00 AM] Mohit Sharma Designer 65: noted
`;

const silent = `
6/12/26, 9:00 am - You added +965 9672 6622
6/12/26, 9:01 am - Mohit Sharma Designer 65: following up
`;

const partial = `
[10/27/26, 11:20:44 AM] Client: Third payment done
[10/27/26, 11:21:00 AM] Client: Third payment done
[11/23/26, 8:47:51 PM] Mohit: kindly process the next installment
`;

const invoice = "6/12/26, 9:00 am - Rahul: invoice 1/15/26 is attached\n";

const phoneRow = compileText(phoneChat, "Dental Lab.txt");
assert.strictEqual(phoneRow[2], "2 (+965 9672 6622)");

const silentRow = compileText(silent, "Quiet client.txt");
assert.strictEqual(silentRow[2], "0 (+965 9672 6622)");

const partialRow = compileText(partial, "Installments.txt");
assert.strictEqual(partialRow[6], "Partial");
assert.strictEqual(partialRow[5], "Installment pending");
assert.ok(partialRow[7].includes("next installment"));

assert.strictEqual(detectMonthFirst(invoice), false);
assert.strictEqual(compileText(invoice, "Invoice.txt", false)[8], "2026-12-06");

console.log("compile_export.js ok");
