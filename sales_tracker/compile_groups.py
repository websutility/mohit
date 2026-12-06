#!/usr/bin/env python3
"""Compile WhatsApp group exports into a sales-tracker CSV.

Reads the .txt files produced by WhatsApp's "Export chat" (without media).
One row per group. Qualitative fields are filled only from explicit messages.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff"), None)

HEADER = re.compile(
    r"""^(?:
        \[(?P<d1>\d{1,2}[./-]\d{1,2}[./-]\d{2,4}),\s+
        (?P<t1>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?)\]\s*
        (?P<r1>.*)
        |
        (?P<d2>\d{1,2}[./-]\d{1,2}[./-]\d{2,4}),\s+
        (?P<t2>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?)\s+
        [-–—]\s+
        (?P<r2>.*)
    )$""",
    re.IGNORECASE | re.VERBOSE,
)

SENDER_SPLIT = re.compile(r"^([^:]{1,80}?):\s(.*)$", re.DOTALL)
CREATED = re.compile(
    r'^(?P<actor>.+?) created (?:this )?group ["“](?P<name>.+?)["”]\s*$',
    re.IGNORECASE,
)
SUBJECT = re.compile(
    r'changed the subject (?:from ["“].+?["”] )?to ["“](?P<name>.+?)["”]',
    re.IGNORECASE,
)
ADDED = re.compile(r"^(?P<actor>.+?) added (?P<people>.+?)\s*$", re.IGNORECASE)
REMOVED = re.compile(r"^(?P<actor>.+?) removed (?P<people>.+?)\s*$", re.IGNORECASE)
JOINED = re.compile(r"^(?P<who>.+?) joined using\b", re.IGNORECASE)
LEFT = re.compile(r"^(?P<who>.+?) left\s*$", re.IGNORECASE)

MEDIA = re.compile(
    r"^(?:<media omitted>|image omitted|video omitted|audio omitted|"
    r"sticker omitted|gif omitted|contact card omitted|document omitted|"
    r"\.vcf \(file attached\)|.+\.(?:jpg|png|mp4|opus|pdf|webp) \(file attached\))$",
    re.IGNORECASE,
)

PROJECT_NAME = re.compile(
    r"\b(?:project name\s*(?:is|:|-)\s*|project\s*:\s*|project called\s+)(.+)",
    re.IGNORECASE,
)
SCOPE = re.compile(
    r"\b(?:(?:project )?scope\s*(?:is|:|-)\s*)(.+)",
    re.IGNORECASE,
)
REQUIREMENT = re.compile(
    r"\b(?:requirements?\s*(?:are|is|:|-)\s*|looking for\s+|client (?:wants|needs)\s+)(.+)",
    re.IGNORECASE,
)

SALE_NO = re.compile(
    r"\b(?:"
    r"not interested|"
    r"deal (?:off|cancelled|canceled|dropped)|"
    r"will not proceed|"
    r"payment not (?:received|done)|"
    r"cancel(?:led|ed) the (?:deal|order|project)|"
    r"lost the deal"
    r")\b",
    re.IGNORECASE,
)
SALE_YES = re.compile(
    r"\b(?:"
    r"payment (?:has been |is )?received|"
    r"payment (?:done|completed|successful|credited)|"
    r"advance (?:received|paid|mil gay[aei]|aa gay[aei]|de diya)|"
    r"token (?:received|paid|de diya)|"
    r"(?:amount|money|paise) (?:received|credited|aa gay[aei])|"
    r"invoice (?:is )?paid|"
    r"payment ho (?:gaya|gayi|gya)|"
    r"utr[\s:-]*\d{6,}|"
    r"deal (?:closed|done|final|pakka|finalised|finalized)|"
    r"sale (?:closed|done)|"
    r"(?:po|purchase order|work order) (?:received|attached|shared|confirmed)|"
    r"booking (?:confirmed|confirm|ho gay[aei]|ho gya)|"
    r"order confirmed"
    r")\b",
    re.IGNORECASE,
)

NEXT_DUE = re.compile(
    r"\b(?:next|another|remaining|further)\s+install?ments?\b|\binstall?ment is pending\b",
    re.IGNORECASE,
)

STATUS_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "iOS approval pending",
        re.compile(
            r"\b(?:ios approval pending|approval in ios|in review for ios|waiting for reviewed)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Stalled",
        re.compile(
            r"\b(?:not interested|deal (?:off|cancelled|canceled|dropped)|"
            r"will not proceed|lost the deal)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Installment pending",
        NEXT_DUE,
    ),
    (
        "Closed",
        SALE_YES,
    ),
    (
        "Meeting done",
        re.compile(
            r"\b(?:meeting (?:is |was )?(?:done|over|completed|happened)|"
            r"call (?:is |was )?done|we met|had a (?:call|meeting|demo)|"
            r"demo (?:is |was )?done)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Meeting scheduled",
        re.compile(
            r"\b(?:zoom\.us|meet\.google|teams\.microsoft|"
            r"meeting (?:scheduled|fixed)|let'?s meet|"
            r"(?:demo|call|meeting) (?:at|on|tomorrow|today))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Proposal sent",
        re.compile(
            r"\b(?:quot(?:e|ation)|proposal|estimate|proforma|"
            r"sharing the (?:quote|quotation|proposal|estimate))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Negotiating",
        re.compile(
            r"\b(?:discount|too (?:high|costly|expensive)|budget|"
            r"revise the (?:quote|price|cost|rate)|final price|negotiation)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Follow-up pending",
        re.compile(
            r"\b(?:follow(?:ing|ed)? up|gentle reminder|any update|waiting for your)\b",
            re.IGNORECASE,
        ),
    ),
)

COLUMNS = [
    "Group name",
    "Participants",
    "Client messages",
    "Project name",
    "Project scope",
    "Current status",
    "Sale done",
    "Evidence",
    "Last message date",
]

PHONE_SENDER = re.compile(r"^\+?[\d][\d\s\-()]{6,}$")


@dataclass
class Message:
    when: date
    sender: str
    body: str
    system: bool


@dataclass
class GroupRow:
    group_name: str
    participants: list[str] = field(default_factory=list)
    client_messages: str = ""
    project_name: str = ""
    project_scope: str = ""
    status: str = "Unclear"
    sale: str = "Unclear"
    evidence: str = ""
    last_message_date: str = ""

    def as_csv(self) -> list[str]:
        return [
            self.group_name,
            ", ".join(self.participants),
            self.client_messages,
            self.project_name,
            self.project_scope,
            self.status,
            self.sale,
            self.evidence,
            self.last_message_date,
        ]


def clean(text: str) -> str:
    text = text.translate(INVISIBLE).replace("\u202f", " ").replace("\xa0", " ")
    return text.strip()


def detect_month_first(text: str) -> bool:
    first_over = False
    second_over = False
    for raw_line in text.splitlines():
        match = HEADER.match(clean(raw_line))
        if not match:
            continue
        raw_date = match.group("d1") or match.group("d2")
        first, second, _year = (int(part) for part in re.split(r"[./-]", raw_date))
        first_over = first_over or first > 12
        second_over = second_over or second > 12
    return second_over and not first_over


def parse_date(raw: str, *, month_first: bool) -> date:
    parts = re.split(r"[./-]", raw)
    a, b, y = (int(p) for p in parts)
    if y < 100:
        y += 2000
    day, month = (b, a) if month_first else (a, b)
    if month > 12 and day <= 12:
        day, month = month, day
    return date(y, month, day)


def people_list(raw: str) -> list[str]:
    parts = re.split(r",\s*|\s+and\s+", raw)
    return [part.strip(" .") for part in parts if part.strip(" .")]


def note_system(text: str, participants: set[str], names: list[str]) -> None:
    created = CREATED.match(text)
    if created:
        participants.add(created.group("actor").strip())
        names.append(created.group("name").strip())
        return
    subject = SUBJECT.search(text)
    if subject:
        names.append(subject.group("name").strip())
        return
    added = ADDED.match(text)
    if added:
        participants.add(added.group("actor").strip())
        participants.update(people_list(added.group("people")))
        return
    removed = REMOVED.match(text)
    if removed:
        participants.add(removed.group("actor").strip())
        for person in people_list(removed.group("people")):
            participants.discard(person)
        return
    joined = JOINED.match(text)
    if joined:
        participants.add(joined.group("who").strip())
        return
    left = LEFT.match(text)
    if left:
        who = left.group("who").strip()
        if "end-to-end encrypted" not in who.lower():
            participants.discard(who)


def parse_export(text: str, *, month_first: bool = False) -> tuple[list[Message], set[str], list[str]]:
    messages: list[Message] = []
    participants: set[str] = set()
    names: list[str] = []
    current: Message | None = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        current.body = current.body.strip()
        if current.body:
            messages.append(current)
        current = None

    for raw_line in text.splitlines():
        line = clean(raw_line)
        if not line:
            if current is not None and not current.system:
                current.body += "\n"
            continue
        header = None
        match = HEADER.match(line)
        if match:
            raw_date = match.group("d1") or match.group("d2")
            rest = match.group("r1") if match.group("r1") is not None else match.group("r2")
            try:
                when = parse_date(raw_date, month_first=month_first)
            except ValueError:
                when = None
            if when is not None:
                header = (when, rest or "")
        if header is None:
            if current is not None:
                current.body = f"{current.body}\n{line}".strip()
            continue
        flush()
        when, rest = header
        sender_match = SENDER_SPLIT.match(rest)
        if sender_match:
            sender = sender_match.group(1).strip()
            body = sender_match.group(2).strip()
            current = Message(when, sender, body, system=False)
            participants.add(sender)
        else:
            current = Message(when, "", rest, system=True)
            note_system(rest, participants, names)
    flush()
    return messages, participants, names


def clip(text: str, limit: int = 220) -> str:
    text = re.sub(r"\s+", " ", text).strip(" .-")
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def latest_capture(messages: list[Message], pattern: re.Pattern[str]) -> str:
    found = ""
    for message in messages:
        if message.system or MEDIA.match(message.body):
            continue
        match = pattern.search(message.body)
        if not match:
            continue
        captured = clip(match.group(1))
        if len(captured) < 8:
            continue
        if re.fullmatch(r"(?:to )?(?:meet|talk|connect|discuss|call)(?: tomorrow| today)?", captured, re.I):
            continue
        found = captured
    return found


def is_phone_sender(name: str) -> bool:
    digits = re.sub(r"\D", "", name)
    return len(digits) >= 8 and PHONE_SENDER.match(name.strip()) is not None


def client_senders(messages: list[Message], roster: set[str] | None = None) -> list[str]:
    seen: list[str] = []
    for message in messages:
        if message.system or not message.sender or message.sender in seen:
            continue
        seen.append(message.sender)
    phones: list[str] = []
    for name in [*seen, *sorted(roster or (), key=str.casefold)]:
        if is_phone_sender(name) and name not in phones:
            phones.append(name)
    if phones:
        return phones
    return [
        sender
        for sender in seen
        if "webs utility" not in sender.casefold() and sender.casefold() != "you"
    ]


def client_message_count(messages: list[Message], roster: set[str] | None = None) -> tuple[int, list[str]]:
    clients = set(client_senders(messages, roster))
    count = sum(1 for message in messages if not message.system and message.sender in clients)
    return count, sorted(clients, key=str.casefold)


def human_messages(messages: list[Message]) -> list[Message]:
    return [
        message
        for message in messages
        if not message.system and message.body and not MEDIA.match(message.body)
    ]


def sale_state(messages: list[Message]) -> tuple[str, Message | None]:
    state = "Unclear"
    evidence: Message | None = None
    evidence_at = -1
    humans = human_messages(messages)
    for index, message in enumerate(humans):
        if SALE_NO.search(message.body):
            state = "No"
            evidence = message
            evidence_at = index
        elif SALE_YES.search(message.body):
            state = "Yes"
            evidence = message
            evidence_at = index
    if state == "Yes" and evidence_at >= 0:
        later = humans[evidence_at + 1 :]
        asked_again = any(NEXT_DUE.search(message.body) for message in later)
        paid_again = any(SALE_YES.search(message.body) for message in later)
        if asked_again and not paid_again:
            state = "Partial"
    return state, evidence


def current_status(messages: list[Message]) -> tuple[str, Message | None]:
    for message in reversed(human_messages(messages)):
        for label, pattern in STATUS_RULES:
            if pattern.search(message.body):
                return label, message
    return "Unclear", None


def quote(message: Message) -> str:
    who = message.sender or "system"
    return f"{message.when.isoformat()} {who}: {clip(message.body, 160)}"


def load_participants(path: Path) -> list[str]:
    names: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        name = clean(line)
        if name and not name.startswith("#"):
            names.append(name)
    return names


def group_name_from(path: Path, discovered: list[str]) -> str:
    if discovered:
        return discovered[-1]
    stem = path.stem
    stem = re.sub(r"^WhatsApp Chat with ", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^WhatsApp Chat - ", "", stem, flags=re.IGNORECASE)
    return stem.strip() or path.stem


def read_export(path: Path) -> str:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith(".txt")]
            if not names:
                raise ValueError(f"no chat text inside {path.name}")
            preferred = sorted(names, key=lambda name: (not name.lower().endswith("_chat.txt"), name))
            return archive.read(preferred[0]).decode("utf-8", errors="replace")
    return path.read_text(encoding="utf-8", errors="replace")


def sidecar(path: Path) -> Path | None:
    candidate = path.with_suffix(".participants.txt")
    if candidate.exists():
        return candidate
    return None


def compile_export(path: Path, *, month_first: bool | None = None) -> GroupRow:
    text = read_export(path)
    if month_first is None:
        month_first = detect_month_first(text)
    messages, speakers, names = parse_export(text, month_first=month_first)
    extra = sidecar(path)
    if extra:
        participants = load_participants(extra)
    else:
        participants = sorted(speakers, key=str.casefold)
    humans = human_messages(messages)
    project = latest_capture(humans, PROJECT_NAME)
    scope = latest_capture(humans, SCOPE) or latest_capture(humans, REQUIREMENT)
    status, status_message = current_status(messages)
    sale, sale_message = sale_state(messages)
    roster = set(speakers)
    if extra:
        roster.update(participants)
    client_count, clients = client_message_count(messages, roster)
    if clients:
        client_cell = f"{client_count} ({', '.join(clients)})"
    else:
        client_cell = "0"
    bits: list[str] = []
    if status_message is not None:
        bits.append(f"Status: {quote(status_message)}")
    if sale_message is not None and sale_message is not status_message:
        bits.append(f"Sale: {quote(sale_message)}")
    last = humans[-1].when.isoformat() if humans else (messages[-1].when.isoformat() if messages else "")
    return GroupRow(
        group_name=group_name_from(path, names),
        participants=participants,
        client_messages=client_cell,
        project_name=project,
        project_scope=scope,
        status=status,
        sale=sale,
        evidence=" | ".join(bits),
        last_message_date=last,
    )


def exports_in(folder: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(folder.iterdir()):
        if not path.is_file():
            continue
        if path.name.endswith(".participants.txt"):
            continue
        if path.suffix.lower() in {".txt", ".zip"}:
            files.append(path)
    return files


def write_csv(rows: list[GroupRow], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(row.as_csv())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile WhatsApp group exports into a sales CSV.")
    parser.add_argument("folder", type=Path, help="Folder of WhatsApp .txt or .zip exports")
    parser.add_argument("-o", "--output", type=Path, required=True, help="CSV path to write")
    order_flags = parser.add_mutually_exclusive_group()
    order_flags.add_argument("--mdy", action="store_true", help="Read ambiguous dates as month/day/year")
    order_flags.add_argument("--dmy", action="store_true", help="Read ambiguous dates as day/month/year")
    args = parser.parse_args(argv)
    files = exports_in(args.folder)
    if not files:
        print(f"No chat exports in {args.folder}", file=sys.stderr)
        return 1
    if args.mdy:
        order: bool | None = True
    elif args.dmy:
        order = False
    else:
        order = None
    rows = [compile_export(path, month_first=order) for path in files]
    rows.sort(key=lambda row: row.group_name.casefold())
    write_csv(rows, args.output)
    print(f"Wrote {len(rows)} group(s) to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
