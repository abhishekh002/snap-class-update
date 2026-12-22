"""Offline identity checks with generated image bytes and synthetic vectors."""

from base64 import b64encode
from io import BytesIO
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from src.pipelines.exam_identity import verify_exam_face


def frame(width=320):
    buf = BytesIO()
    Image.new("RGB", (width, 240)).save(buf, "JPEG")
    return b64encode(buf.getvalue()).decode("ascii")


class ExamIdentityTests(TestCase):
    def setUp(self):
        self.profile = [0.1] * 128
        self.encode = Mock(return_value=[self.profile])
        pipeline = SimpleNamespace(FACE_MATCH_THRESHOLD=0.6, get_face_embeddings=self.encode)
        self.enterContext(patch.dict(sys.modules, {"src.pipelines.face_pipeline": pipeline}))

    def test_exactly_one_matching_face(self):
        verification = verify_exam_face(self.profile, frame(), student_id=7)
        self.assertEqual(verification["matched_face_id"], "7")
        self.assertIs(verification["verified"], True)
        self.assertEqual(verification["distance"], 0)
        self.assertEqual(verification["threshold"], 0.6)
        self.assertEqual(self.encode.call_args.args[0].shape, (240, 320, 3))

    def test_rejects_absent_multiple_wrong_and_invalid_faces(self):
        cases = (
            ([], "No face detected"),
            ([self.profile, self.profile], "Multiple faces detected"),
            ([[0.8] * 128], "Face did not match"),
            ([[float("nan")] * 128], "Face could not be verified"),
            ([[1]], "Face could not be verified"),
        )
        for observed, message in cases:
            with self.subTest(count=len(observed)), self.assertRaisesRegex(PermissionError, message):
                self.encode.return_value = observed
                verify_exam_face(self.profile, frame(), student_id=7)

    def test_distance_boundary_and_string_id(self):
        profile = [0.0, 1.0] + [0.0] * 126
        self.encode.return_value = [[0.6, *profile[1:]]]
        result = verify_exam_face(profile, frame(), student_id="7")
        self.assertIs(result["verified"], True)
        self.assertEqual(result["matched_face_id"], "7")
        self.encode.return_value = [[0.600001, *profile[1:]]]
        with self.assertRaisesRegex(PermissionError, "Face did not match"):
            verify_exam_face(profile, frame(), student_id="7")

    def test_missing_or_invalid_enrollment_is_never_accepted(self):
        for profile in (None, [], [0] * 128, [float("inf")] * 128, "invalid"):
            with self.assertRaises(PermissionError):
                verify_exam_face(profile, frame(), student_id=7)
        self.encode.assert_not_called()

    def test_bad_or_oversized_camera_input_never_reaches_encoder(self):
        for capture in ("", True, "bad-data", frame(950), "a" * 600001):
            with self.assertRaises(ValueError):
                verify_exam_face(self.profile, capture, student_id=7)
        self.encode.assert_not_called()
