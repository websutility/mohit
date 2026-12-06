# WhatsApp sales groups

Compiles WhatsApp group exports into one sales sheet: group name, participants, project name, project scope, current status, and whether a sale was closed.

The live sheet is [WhatsApp sales groups](https://docs.google.com/spreadsheets/d/1O7sco-EgJGxfqqK21cQaGIW27BVBnBMJHlr8E3PWKGY/edit). Drop exports in the [Chat exports](https://drive.google.com/drive/folders/1oVBRNkEPSrth-XqhLrvmxcQkYV5oqxOT) folder.

```bash
python3 sales_tracker/compile_groups.py sales_tracker/inbox -o sales_tracker/out/sales-groups.csv
```

Export each group in WhatsApp with **Export chat → Without media**. Put the `.txt` file in `sales_tracker/inbox`. For people who never typed, add a sibling file `WhatsApp Chat with <group>.participants.txt` with one name per line.

**Client messages** counts messages sent by the client. A phone number in the group is treated as the client. When nobody appears as a phone number, everyone except Webs Utility staff and the exporting phone is counted. A sale is marked **Yes** only when a message says payment was received, an invoice was paid, an advance was taken, a purchase order was confirmed, or the deal was closed. Project name and scope stay blank unless the chat states them.

Dates are taken from the timestamp on each message. Ambiguous dates are day-first unless a timestamp itself shows the month comes first. `--dmy` and `--mdy` force one order. A number inside a message does not change the order.

## Automatic rows

New `.zip` or `.txt` exports in the Chat exports folder are added to the same Google Sheet by the Apps Script in `sales_tracker/apps_script/Code.gs`. A repeat export of a group that is already on the sheet updates that row. The Dental Lab export already on the sheet is skipped.

Turn it on once: open the sheet, choose **Extensions → Apps Script**, replace the sample with `Code.gs`, select `install`, and run it. After Google’s permission screen, the script checks the folder every 10 minutes.
