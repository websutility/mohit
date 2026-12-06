import tempfile
import unittest
from pathlib import Path

from compile_groups import compile_export, detect_month_first, parse_date, parse_export


ANDROID = """
6/12/26, 9:40 pm - Messages and calls are end-to-end encrypted. No one outside of this chat, not even WhatsApp, can read or listen to them.
6/12/26, 9:41 pm - You created group "City School ERP"
6/12/26, 9:41 pm - You added Rahul
6/12/26, 9:42 pm - You added Priya and Amit
6/12/26, 9:50 pm - Rahul: Project name: City School transport
6/12/26, 9:51 pm - Priya: Scope: GPS on 40 buses plus a parent app
6/12/26, 10:10 pm - Rahul: Sharing the quotation today
7/12/26, 11:00 am - Amit: The price is too high for our budget
8/12/26, 4:00 pm - Rahul: Let's meet tomorrow
https://meet.google.com/abc-defg-hij
9/12/26, 6:15 pm - Priya: Payment received. UTR 123456789012
"""

IOS = """[6/12/26, 7:41:22 PM] Neha: Following up on the demo
[6/12/26, 7:42:01 PM] Vikram: Please pay the advance, payment is pending
[6/12/26, 8:01:00 PM] Vikram: We are not interested
"""

LEFT = """
1/1/26, 10:00 am - You created group "Old deal"
1/1/26, 10:01 am - You added Sana
1/2/26, 10:00 am - Sana left
1/3/26, 10:00 am - Rohan: Any update on this?
"""


class ParseTests(unittest.TestCase):
    def test_indian_date_is_day_first(self) -> None:
        self.assertEqual(parse_date("6/12/26", month_first=False).isoformat(), "2026-12-06")

    def test_impossible_month_swaps(self) -> None:
        self.assertEqual(parse_date("13/1/2026", month_first=True).isoformat(), "2026-01-13")

    def test_android_group_fields(self) -> None:
        messages, people, names = parse_export(ANDROID)
        self.assertEqual(names, ["City School ERP"])
        self.assertIn("Rahul", people)
        self.assertIn("Priya", people)
        self.assertIn("Amit", people)
        self.assertIn("You", people)
        quoted = [message.body for message in messages if message.sender == "Rahul"]
        self.assertTrue(any("meet.google.com" in body for body in quoted))

    def test_compile_sale_and_scope(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "WhatsApp Chat with City School.txt"
            path.write_text(ANDROID, encoding="utf-8")
            row = compile_export(path)
        self.assertEqual(row.group_name, "City School ERP")
        self.assertEqual(row.project_name, "City School transport")
        self.assertEqual(row.project_scope, "GPS on 40 buses plus a parent app")
        self.assertEqual(row.sale, "Yes")
        self.assertEqual(row.status, "Closed")
        self.assertEqual(row.last_message_date, "2026-12-09")
        self.assertIn("Rahul", row.participants)

    def test_pending_payment_is_not_a_sale(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "WhatsApp Chat with Hostel.txt"
            path.write_text(IOS, encoding="utf-8")
            row = compile_export(path)
        self.assertEqual(row.sale, "No")
        self.assertEqual(row.status, "Stalled")
        self.assertEqual(row.group_name, "Hostel")
        self.assertEqual(row.project_name, "")

    def test_member_list_replaces_speakers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chat = root / "WhatsApp Chat with Hostel.txt"
            chat.write_text(IOS, encoding="utf-8")
            chat.with_suffix(".participants.txt").write_text("Neha\nVikram\nSilent Client\n", encoding="utf-8")
            row = compile_export(chat)
        self.assertEqual(row.participants, ["Neha", "Vikram", "Silent Client"])

    def test_month_first_export_marks_a_later_installment_partial(self) -> None:
        chat = """
[9/15/26, 9:25:17 PM] Avinash: Any update
[10/27/26, 11:20:44 AM] Client: Third payment done
[11/23/26, 8:47:51 PM] Mohit: kindly process the next installment
[12/6/26, 10:14:35 AM] Avinash: Approval in iOS
"""
        self.assertTrue(detect_month_first(chat))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Dental Lab.txt"
            path.write_text(chat, encoding="utf-8")
            row = compile_export(path)
        self.assertEqual(row.last_message_date, "2026-12-06")
        self.assertEqual(row.sale, "Partial")
        self.assertEqual(row.status, "iOS approval pending")

    def test_client_message_count_uses_the_phone_number(self) -> None:
        chat = """
[9/15/26, 9:00:00 AM] Avinash Dutta Sales Manager Webs Utility: hello
[9/15/26, 9:01:00 AM] +965 9672 6622: yes
[9/15/26, 9:02:00 AM] +965 9672 6622: send the link
[9/15/26, 9:03:00 AM] Mohit Sharma Designer 65: noted
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Dental Lab.txt"
            path.write_text(chat, encoding="utf-8")
            row = compile_export(path)
        self.assertEqual(row.client_messages, "2 (+965 9672 6622)")

    def test_silent_phone_in_the_roster_is_the_client(self) -> None:
        chat = """
6/12/26, 9:00 am - You added +965 9672 6622
6/12/26, 9:01 am - Mohit Sharma Designer 65: following up
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Quiet client.txt"
            path.write_text(chat, encoding="utf-8")
            row = compile_export(path)
        self.assertEqual(row.client_messages, "0 (+965 9672 6622)")

    def test_repeated_payment_same_day_stays_partial(self) -> None:
        chat = """
[10/27/26, 11:20:44 AM] Client: Third payment done
[10/27/26, 11:21:00 AM] Client: Third payment done
[11/23/26, 8:47:51 PM] Mohit: kindly process the next installment
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Installments.txt"
            path.write_text(chat, encoding="utf-8")
            row = compile_export(path)
        self.assertEqual(row.sale, "Partial")
        self.assertEqual(row.status, "Installment pending")
        self.assertIn("next installment", row.evidence)

    def test_message_text_does_not_flip_the_date_order(self) -> None:
        chat = "6/12/26, 9:00 am - Rahul: invoice 1/15/26 is attached\n"
        self.assertFalse(detect_month_first(chat))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Invoice.txt"
            path.write_text(chat, encoding="utf-8")
            row = compile_export(path, month_first=False)
        self.assertEqual(row.last_message_date, "2026-12-06")

    def test_someone_who_left_is_removed(self) -> None:
        messages, people, names = parse_export(LEFT)
        self.assertNotIn("Sana", people)
        self.assertIn("Rohan", people)
        self.assertEqual(names, ["Old deal"])
        self.assertTrue(messages)


if __name__ == "__main__":
    unittest.main()
