"""User:Pass import: ordinary windows, a few at a time, signed in by the person."""

import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

from classes.operation_result import OperationResult
from utils import ui

PAIRS = [("alice", "pw-a"), ("bob", "pw-b"), ("carl", "pw-c")]
CLOSED = OperationResult.failure("SIGN_IN_NOT_COMPLETED", "No Account", "Closed.")


def signed_in(name):
    return OperationResult.success(data=name)


class GuidedImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, limit=2, pairs=PAIRS):
        dialog = ui._GuidedSignInDialog(pairs, limit)
        self.addCleanup(dialog.deleteLater)
        self.opened = []
        dialog.sign_in_requested.connect(lambda index, _area: self.opened.append(index))
        dialog.start()
        return dialog

    def texts(self, dialog):
        return [status.text() for status, _retry in dialog._rows]

    def test_only_the_chosen_number_of_windows_opens(self):
        dialog = self.make(limit=2)
        self.assertEqual(self.opened, [0, 1])
        self.assertEqual(self.texts(dialog), ["Sign in now", "Sign in now", "Waiting"])

    def test_closing_a_signed_in_window_opens_the_next_in_its_place(self):
        dialog = self.make(limit=2)
        dialog.finish(0, signed_in("Alice"))
        self.assertEqual(self.opened, [0, 1, 2])
        self.assertEqual(self.texts(dialog), ["Added", "Sign in now", "Sign in now"])
        self.assertEqual(dialog._close_btn.text(), "Stop")
        dialog.finish(1, signed_in("bob"))
        dialog.finish(2, signed_in("carl"))
        self.assertEqual(dialog._progress.text(), "3 of 3 added")
        self.assertEqual(dialog._close_btn.text(), "Close")

    def test_a_window_closed_without_signing_in_can_be_retried(self):
        dialog = self.make(limit=1, pairs=PAIRS[:1])
        dialog.finish(0, CLOSED)
        self.assertEqual(self.texts(dialog), ["Not signed in"])
        retry = dialog._rows[0][1]
        self.assertFalse(retry.isHidden())
        retry.click()
        self.assertEqual(self.opened, [0, 0])
        self.assertEqual(self.texts(dialog), ["Sign in now"])

    def test_accounts_signed_in_in_each_others_window_are_both_added(self):
        dialog = self.make(limit=2, pairs=PAIRS[:2])
        dialog.finish(0, signed_in("bob"))
        self.assertEqual(self.texts(dialog), ["Not signed in", "Added"])
        dialog.finish(1, signed_in("alice"))
        self.assertEqual(self.texts(dialog), ["Added", "Added"])

    def test_an_email_login_is_marked_in_its_own_row(self):
        dialog = self.make(limit=1, pairs=[("me@example.com", "pw")])
        dialog.finish(0, signed_in("alice"))
        self.assertEqual(self.texts(dialog), ["Added"])

    def test_the_copied_password_does_not_stay_on_the_clipboard(self):
        dialog = self.make(limit=1)
        dialog._copy(0, 0)
        self.assertEqual(QApplication.clipboard().text(), "alice")
        dialog._copy(0, 1)
        self.assertEqual(QApplication.clipboard().text(), "pw-a")
        dialog.done(0)
        self.assertEqual(QApplication.clipboard().text(), "")

    def test_stopping_asks_first_then_closes_the_windows(self):
        dialog = self.make(limit=2)
        with patch.object(ui.QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            dialog.reject()
        self.assertFalse(dialog.stop_event.is_set())
        with patch.object(ui.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dialog.reject()
        self.assertTrue(dialog.stop_event.is_set())
        dialog.finish(0, CLOSED)
        self.assertEqual(self.opened, [0, 1])


if __name__ == "__main__":
    unittest.main()
