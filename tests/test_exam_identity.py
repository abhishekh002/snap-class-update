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
        verify_exam_face(self.profile, frame())
        self.assertEqual(self.encode.call_args.args[0].shape, (240, 320, 3))

    def test_rejects_absent_multiple_wrong_and_invalid_faces(self):
        for observed in ([], [self.profile, self.profile], [[0.8] * 128], [[float("nan")] * 128], [[1]]):
            with self.subTest(count=len(observed)), self.assertRaises(PermissionError):
                self.encode.return_value = observed
                verify_exam_face(self.profile, frame())

    def test_missing_or_invalid_enrollment_is_never_accepted(self):
        for profile in (None, [], [0] * 128, [float("inf")] * 128, "invalid"):
            with self.assertRaises(PermissionError):
                verify_exam_face(profile, frame())
        self.encode.assert_not_called()

    def test_bad_or_oversized_camera_input_never_reaches_encoder(self):
        for capture in ("", True, "bad-data", frame(950), "a" * 600001):
            with self.assertRaises(ValueError):
                verify_exam_face(self.profile, capture)
        self.encode.assert_not_called()
