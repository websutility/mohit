// Compiles one WhatsApp chat export into a sales-sheet row.
// Runs in Node and in the Google Apps Script project.

const INVISIBLE = /[\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff]/g;
const HEADER = /^(?:\[(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}),\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?)\]\s*(.*)|(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}),\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?)\s+[-–—]\s+(.*))$/i;
const SENDER_SPLIT = /^([^:]{1,80}?):\s([\s\S]*)$/;
const CREATED = /^(.+?) created (?:this )?group ["“](.+?)["”]\s*$/i;
const SUBJECT = /changed the subject (?:from ["“].+?["”] )?to ["“](.+?)["”]/i;
const ADDED = /^(.+?) added (.+?)\s*$/i;
const REMOVED = /^(.+?) removed (.+?)\s*$/i;
const JOINED = /^(.+?) joined using\b/i;
const LEFT = /^(.+?) left\s*$/i;
const MEDIA = /^(?:<media omitted>|image omitted|video omitted|audio omitted|sticker omitted|gif omitted|contact card omitted|document omitted|\.vcf \(file attached\)|.+\.(?:jpg|png|mp4|opus|pdf|webp) \(file attached\))$/i;
const PROJECT_NAME = /\b(?:project name\s*(?:is|:|-)\s*|project\s*:\s*|project called\s+)(.+)/i;
const SCOPE = /\b(?:(?:project )?scope\s*(?:is|:|-)\s*)(.+)/i;
const REQUIREMENT = /\b(?:requirements?\s*(?:are|is|:|-)\s*|looking for\s+|client (?:wants|needs)\s+)(.+)/i;
const SALE_NO = /\b(?:not interested|deal (?:off|cancelled|canceled|dropped)|will not proceed|payment not (?:received|done)|cancel(?:led|ed) the (?:deal|order|project)|lost the deal)\b/i;
const SALE_YES = /\b(?:payment (?:has been |is )?received|payment (?:done|completed|successful|credited)|advance (?:received|paid|mil gay[aei]|aa gay[aei]|de diya)|token (?:received|paid|de diya)|(?:amount|money|paise) (?:received|credited|aa gay[aei])|invoice (?:is )?paid|payment ho (?:gaya|gayi|gya)|utr[\s:-]*\d{6,}|deal (?:closed|done|final|pakka|finalised|finalized)|sale (?:closed|done)|(?:po|purchase order|work order) (?:received|attached|shared|confirmed)|booking (?:confirmed|confirm|ho gay[aei]|ho gya)|order confirmed)\b/i;
const NEXT_DUE = /\b(?:next|another|remaining|further)\s+install?ments?\b|\binstall?ment is pending\b/i;
const PHONE_SENDER = /^\+?[\d][\d\s\-()]{6,}$/;
const STATUS_RULES = [
  ["iOS approval pending", /\b(?:ios approval pending|approval in ios|in review for ios|waiting for reviewed)\b/i],
  ["Stalled", /\b(?:not interested|deal (?:off|cancelled|canceled|dropped)|will not proceed|lost the deal)\b/i],
  ["Installment pending", NEXT_DUE],
  ["Closed", SALE_YES],
  ["Meeting done", /\b(?:meeting (?:is |was )?(?:done|over|completed|happened)|call (?:is |was )?done|we met|had a (?:call|meeting|demo)|demo (?:is |was )?done)\b/i],
  ["Meeting scheduled", /\b(?:zoom\.us|meet\.google|teams\.microsoft|meeting (?:scheduled|fixed)|let'?s meet|(?:demo|call|meeting) (?:at|on|tomorrow|today))\b/i],
  ["Proposal sent", /\b(?:quot(?:e|ation)|proposal|estimate|proforma|sharing the (?:quote|quotation|proposal|estimate))\b/i],
  ["Negotiating", /\b(?:discount|too (?:high|costly|expensive)|budget|revise the (?:quote|price|cost|rate)|final price|negotiation)\b/i],
  ["Follow-up pending", /\b(?:follow(?:ing|ed)? up|gentle reminder|any update|waiting for your)\b/i],
];

const COLUMNS = [
  "Group name",
  "Participants",
  "Client messages",
  "Project name",
  "Project scope",
  "Current status",
  "Sale done",
  "Evidence",
  "Last message date",
];

function clean(text) {
  return String(text || "").replace(INVISIBLE, "").replace(/\u202f/g, " ").replace(/\u00a0/g, " ").trim();
}

function detectMonthFirst(text) {
  let firstOver = false;
  let secondOver = false;
  for (const rawLine of String(text).split(/\r?\n/)) {
    const match = HEADER.exec(clean(rawLine));
    if (!match) continue;
    const rawDate = match[1] || match[4];
    const [first, second] = rawDate.split(/[./-]/).map(Number);
    firstOver = firstOver || first > 12;
    secondOver = secondOver || second > 12;
  }
  return secondOver && !firstOver;
}

function parseDate(raw, monthFirst) {
  const [a, b, yRaw] = raw.split(/[./-]/).map(Number);
  const year = yRaw < 100 ? yRaw + 2000 : yRaw;
  let day = monthFirst ? b : a;
  let month = monthFirst ? a : b;
  if (month > 12 && day <= 12) {
    const swap = day;
    day = month;
    month = swap;
  }
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function peopleList(raw) {
  return raw.split(/,\s*|\s+and\s+/).map((part) => part.trim().replace(/^[.\s]+|[.\s]+$/g, "")).filter(Boolean);
}

function noteSystem(text, participants, names) {
  let match = CREATED.exec(text);
  if (match) {
    participants.add(match[1].trim());
    names.push(match[2].trim());
    return;
  }
  match = SUBJECT.exec(text);
  if (match) {
    names.push(match[1].trim());
    return;
  }
  match = ADDED.exec(text);
  if (match) {
    participants.add(match[1].trim());
    for (const person of peopleList(match[2])) participants.add(person);
    return;
  }
  match = REMOVED.exec(text);
  if (match) {
    participants.add(match[1].trim());
    for (const person of peopleList(match[2])) participants.delete(person);
    return;
  }
  match = JOINED.exec(text);
  if (match) {
    participants.add(match[1].trim());
    return;
  }
  match = LEFT.exec(text);
  if (match && !match[1].toLowerCase().includes("end-to-end encrypted")) {
    participants.delete(match[1].trim());
  }
}

function parseExport(text, monthFirst) {
  const messages = [];
  const participants = new Set();
  const names = [];
  let current = null;
  function flush() {
    if (!current) return;
    current.body = current.body.trim();
    if (current.body) messages.push(current);
    current = null;
  }
  for (const rawLine of String(text).split(/\r?\n/)) {
    const line = clean(rawLine);
    if (!line) {
      if (current && !current.system) current.body += "\n";
      continue;
    }
    const match = HEADER.exec(line);
    if (!match) {
      if (current) current.body = `${current.body}\n${line}`.trim();
      continue;
    }
    flush();
    const when = parseDate(match[1] || match[4], monthFirst);
    const rest = match[3] != null && match[1] ? match[3] : match[6] || "";
    const senderMatch = SENDER_SPLIT.exec(rest);
    if (senderMatch) {
      current = { when, sender: senderMatch[1].trim(), body: senderMatch[2].trim(), system: false };
      participants.add(current.sender);
    } else {
      current = { when, sender: "", body: rest, system: true };
      noteSystem(rest, participants, names);
    }
  }
  flush();
  return { messages, participants, names };
}

function clip(text, limit) {
  const flat = String(text).replace(/\s+/g, " ").replace(/^[.\-\s]+|[.\-\s]+$/g, "");
  if (flat.length <= limit) return flat;
  return `${flat.slice(0, limit - 1).trim()}…`;
}

function latestCapture(messages, pattern) {
  let found = "";
  for (const message of messages) {
    if (message.system || MEDIA.test(message.body)) continue;
    const match = pattern.exec(message.body);
    if (!match) continue;
    const captured = clip(match[1], 220);
    if (captured.length < 8) continue;
    if (/^(?:to )?(?:meet|talk|connect|discuss|call)(?: tomorrow| today)?$/i.test(captured)) continue;
    found = captured;
  }
  return found;
}

function isPhoneSender(name) {
  const digits = String(name).replace(/\D/g, "");
  return digits.length >= 8 && PHONE_SENDER.test(String(name).trim());
}

function clientSenders(messages, roster) {
  const seen = [];
  for (const message of messages) {
    if (message.system || !message.sender || seen.includes(message.sender)) continue;
    seen.push(message.sender);
  }
  const phones = [];
  const rosterNames = Array.from(roster || []).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  for (const name of seen.concat(rosterNames)) {
    if (isPhoneSender(name) && !phones.includes(name)) phones.push(name);
  }
  if (phones.length) return phones;
  return seen.filter((sender) => !sender.toLowerCase().includes("webs utility") && sender.toLowerCase() !== "you");
}

function humanMessages(messages) {
  return messages.filter((message) => !message.system && message.body && !MEDIA.test(message.body));
}

function saleState(messages) {
  let state = "Unclear";
  let evidence = null;
  let evidenceAt = -1;
  const humans = humanMessages(messages);
  humans.forEach((message, index) => {
    if (SALE_NO.test(message.body)) {
      state = "No";
      evidence = message;
      evidenceAt = index;
    } else if (SALE_YES.test(message.body)) {
      state = "Yes";
      evidence = message;
      evidenceAt = index;
    }
  });
  if (state === "Yes" && evidenceAt >= 0) {
    const later = humans.slice(evidenceAt + 1);
    const askedAgain = later.some((message) => NEXT_DUE.test(message.body));
    const paidAgain = later.some((message) => SALE_YES.test(message.body));
    if (askedAgain && !paidAgain) state = "Partial";
  }
  return { state, evidence };
}

function currentStatus(messages) {
  const humans = humanMessages(messages);
  for (let i = humans.length - 1; i >= 0; i -= 1) {
    for (const [label, pattern] of STATUS_RULES) {
      if (pattern.test(humans[i].body)) return { label, message: humans[i] };
    }
  }
  return { label: "Unclear", message: null };
}

function quote(message) {
  return `${message.when} ${message.sender || "system"}: ${clip(message.body, 160)}`;
}

function groupNameFrom(fileName, names) {
  if (names.length) return names[names.length - 1];
  let stem = String(fileName || "Chat").replace(/\.(txt|zip)$/i, "");
  stem = stem.replace(/^WhatsApp Chat with /i, "").replace(/^WhatsApp Chat - /i, "");
  return stem.trim() || fileName;
}

function compileText(text, fileName, monthFirst) {
  const order = monthFirst == null ? detectMonthFirst(text) : monthFirst;
  const parsed = parseExport(text, order);
  const humans = humanMessages(parsed.messages);
  const participants = Array.from(parsed.participants).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  const project = latestCapture(humans, PROJECT_NAME);
  const scope = latestCapture(humans, SCOPE) || latestCapture(humans, REQUIREMENT);
  const status = currentStatus(parsed.messages);
  const sale = saleState(parsed.messages);
  const clients = clientSenders(parsed.messages, parsed.participants);
  const clientCount = parsed.messages.filter((message) => !message.system && clients.includes(message.sender)).length;
  const clientCell = clients.length ? `${clientCount} (${clients.slice().sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase())).join(", ")})` : "0";
  const bits = [];
  if (status.message) bits.push(`Status: ${quote(status.message)}`);
  if (sale.evidence && sale.evidence !== status.message) bits.push(`Sale: ${quote(sale.evidence)}`);
  const last = humans.length ? humans[humans.length - 1].when : (parsed.messages.length ? parsed.messages[parsed.messages.length - 1].when : "");
  return [
    groupNameFrom(fileName, parsed.names),
    participants.join(", "),
    clientCell,
    project,
    scope,
    status.label,
    sale.state,
    bits.join(" | "),
    last,
  ];
}

// Adds or updates one row on the WhatsApp sales groups sheet
// when a new chat export appears in the Drive folder.
// Run install once. After that, syncNewExports runs every 10 minutes.

var FOLDER_ID = "1oVBRNkEPSrth-XqhLrvmxcQkYV5oqxOT";
var SHEET_ID = "1O7sco-EgJGxfqqK21cQaGIW27BVBnBMJHlr8E3PWKGY";
var ALREADY_COMPILED = ["1G3InPJ13fuY1rupAMZZbOPEcYYSnG7we"];

function install() {
  var triggers = ScriptApp.getProjectTriggers();
  for (var i = 0; i < triggers.length; i += 1) {
    if (triggers[i].getHandlerFunction() === "syncNewExports") {
      ScriptApp.deleteTrigger(triggers[i]);
    }
  }
  ScriptApp.newTrigger("syncNewExports").timeBased().everyMinutes(10).create();
  syncNewExports();
}

function syncNewExports() {
  var spreadsheet = SpreadsheetApp.openById(SHEET_ID);
  var sheet = spreadsheet.getSheets()[0];
  var log = syncLog_(spreadsheet);
  var seen = seenVersions_(log);
  ensureHeader_(sheet);
  ALREADY_COMPILED.forEach(function (id) {
    if (isRealVersion_(seen[id])) {
      try {
        attachFileId_(sheet, id, DriveApp.getFileById(id).getName());
      } catch (error) {
        // The file id is already recorded; linking can wait for the next run.
      }
      return;
    }
    try {
      var existing = DriveApp.getFileById(id);
      var version = fileVersion_(existing);
      log.appendRow([id, existing.getName(), new Date(), "skipped", version]);
      seen[id] = version;
      attachFileId_(sheet, id, existing.getName());
    } catch (error) {
      // Try the lookup again next run. A fake version would not match the file.
    }
  });
  var files = DriveApp.getFolderById(FOLDER_ID).getFiles();
  while (files.hasNext()) {
    var file = files.next();
    var id = file.getId();
    var version = fileVersion_(file);
    if (seen[id] === version) continue;
    var name = file.getName();
    if (!/\.(zip|txt)$/i.test(name)) continue;
    try {
      var text = readChat_(file);
      var row = compileText(text, name);
      upsertRow_(sheet, row, id);
      log.appendRow([id, name, new Date(), "synced", version]);
      seen[id] = version;
    } catch (error) {
      log.appendRow([id, name, new Date(), String(error), version]);
      seen[id] = version;
    }
  }
}

function fileVersion_(file) {
  return String(file.getLastUpdated().getTime());
}

function headerPresent_(sheet) {
  return String(sheet.getRange(1, 1).getValue()).trim() === COLUMNS[0];
}

function ensureHeader_(sheet) {
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, COLUMNS.length).setValues([COLUMNS]);
  } else if (!headerPresent_(sheet)) {
    sheet.insertRowBefore(1);
    sheet.getRange(1, 1, 1, COLUMNS.length).setValues([COLUMNS]);
  }
  if (String(sheet.getRange(1, 10).getValue()).trim() !== "File id") {
    sheet.getRange(1, 10).setValue("File id");
  }
}

function normalizeName_(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/i\u0307/g, "i")
    .replace(/[\uFE00-\uFE0F\u{E0100}-\u{E01EF}]/gu, "")
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function attachFileId_(sheet, fileId, fileName) {
  var wanted = normalizeName_(String(fileName).replace(/\.(txt|zip)$/i, ""));
  var height = Math.max(sheet.getLastRow(), 1);
  var names = sheet.getRange(1, 1, height, 1).getValues();
  var ids = sheet.getRange(1, 10, height, 1).getValues();
  var start = headerPresent_(sheet) ? 1 : 0;
  for (var i = start; i < names.length; i += 1) {
    if (String(ids[i][0]) === String(fileId)) return;
  }
  if (!wanted) return;
  for (var j = start; j < names.length; j += 1) {
    if (normalizeName_(names[j][0]) === wanted) {
      sheet.getRange(j + 1, 10).setValue(fileId);
      return;
    }
  }
}

function upsertRow_(sheet, row, fileId) {
  var record = row.slice();
  while (record.length < 9) record.push("");
  record[9] = fileId;
  var height = Math.max(sheet.getLastRow(), 1);
  var names = sheet.getRange(1, 1, height, 1).getValues();
  var ids = sheet.getRange(1, 10, height, 1).getValues();
  var start = headerPresent_(sheet) ? 1 : 0;
  var target = -1;
  var wanted = normalizeName_(row[0]);
  for (var i = start; i < names.length; i += 1) {
    if (String(ids[i][0]) === String(fileId)) {
      target = i;
      break;
    }
  }
  if (target < 0 && wanted) {
    for (var j = start; j < names.length; j += 1) {
      if (normalizeName_(names[j][0]) === wanted) {
        target = j;
        break;
      }
    }
  }
  if (target >= 0) {
    sheet.getRange(target + 1, 1, 1, record.length).setValues([record]);
    return;
  }
  sheet.appendRow(record);
}

function syncLog_(spreadsheet) {
  var log = spreadsheet.getSheetByName("Sync log");
  if (!log) {
    log = spreadsheet.insertSheet("Sync log");
    log.appendRow(["File id", "File name", "When", "Result", "Version"]);
    try {
      log.hideSheet();
    } catch (error) {
      // The log stays visible if this account cannot hide sheets.
    }
  }
  return log;
}

function isRealVersion_(value) {
  return /^\d+$/.test(String(value || ""));
}

function seenVersions_(log) {
  var seen = {};
  var values = log.getDataRange().getValues();
  for (var i = 1; i < values.length; i += 1) {
    var version = String(values[i][4] || "");
    if (!isRealVersion_(version) || !values[i][0]) continue;
    seen[String(values[i][0])] = version;
  }
  return seen;
}

function readChat_(file) {
  var name = file.getName().toLowerCase();
  var blob = file.getBlob();
  if (name.endsWith(".zip") || blob.getContentType() === "application/zip") {
    var parts = Utilities.unzip(blob);
    var chosen = null;
    for (var i = 0; i < parts.length; i += 1) {
      var partName = parts[i].getName().toLowerCase();
      if (!partName.endsWith(".txt")) continue;
      if (!chosen || partName.endsWith("_chat.txt") || partName.endsWith("/chat.txt") || partName === "chat.txt") {
        chosen = parts[i];
        if (partName.endsWith("_chat.txt")) break;
      }
    }
    if (!chosen) throw new Error("No chat text inside " + file.getName());
    return chosen.getDataAsString("UTF-8");
  }
  return blob.getDataAsString("UTF-8");
}
