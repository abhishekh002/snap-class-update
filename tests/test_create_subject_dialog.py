from unittest import TestCase

from src.components.dialog_create_subject import (
    normalize_subject_fields,
    validate_subject_fields,
)


class CreateSubjectDialogTests(TestCase):
    def test_normalizes_subject_fields_before_submission(self):
        code, name, section = normalize_subject_fields(
            "  #702 ea  ",
            "  Data   Science  ",
            "  b  ",
        )

        self.assertEqual(code, "#702EA")
        self.assertEqual(name, "Data Science")
        self.assertEqual(section, "B")

    def test_validation_rejects_missing_fields(self):
        self.assertEqual(
            validate_subject_fields("", "Data Science", "B"),
            "Please enter a subject code.",
        )
        self.assertEqual(
            validate_subject_fields("#702EA", "", "B"),
            "Please enter a subject name.",
        )
        self.assertEqual(
            validate_subject_fields("#702EA", "Data Science", ""),
            "Please enter a section.",
        )
