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
  var seen = seenIds_(log);
  ALREADY_COMPILED.forEach(function (id) {
    if (!seen[id]) {
      log.appendRow([id, "already compiled before sync", new Date(), "skipped"]);
      seen[id] = true;
    }
  });
  ensureHeader_(sheet);
  var files = DriveApp.getFolderById(FOLDER_ID).getFiles();
  while (files.hasNext()) {
    var file = files.next();
    var id = file.getId();
    if (seen[id]) continue;
    var name = file.getName();
    if (!/\.(zip|txt)$/i.test(name)) continue;
    try {
      var text = readChat_(file);
      var row = compileText(text, name);
      upsertRow_(sheet, row);
      log.appendRow([id, name, new Date(), "synced"]);
    } catch (error) {
      log.appendRow([id, name, new Date(), String(error)]);
    }
    seen[id] = true;
  }
}

function ensureHeader_(sheet) {
  if (sheet.getLastRow() === 0 || !sheet.getRange(1, 1).getValue()) {
    sheet.getRange(1, 1, 1, COLUMNS.length).setValues([COLUMNS]);
  }
}

function upsertRow_(sheet, row) {
  var height = Math.max(sheet.getLastRow(), 1);
  var names = sheet.getRange(1, 1, height, 1).getValues();
  for (var i = 1; i < names.length; i += 1) {
    if (String(names[i][0]).trim() === String(row[0]).trim()) {
      sheet.getRange(i + 1, 1, 1, row.length).setValues([row]);
      return;
    }
  }
  sheet.appendRow(row);
}

function syncLog_(spreadsheet) {
  var log = spreadsheet.getSheetByName("Sync log");
  if (!log) {
    log = spreadsheet.insertSheet("Sync log");
    log.appendRow(["File id", "File name", "When", "Result"]);
    try {
      log.hideSheet();
    } catch (error) {
      // The log stays visible if this account cannot hide sheets.
    }
  }
  return log;
}

function seenIds_(log) {
  var seen = {};
  var values = log.getDataRange().getValues();
  for (var i = 1; i < values.length; i += 1) {
    if (values[i][0]) seen[String(values[i][0])] = true;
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
