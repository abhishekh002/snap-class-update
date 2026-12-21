"""One-to-one exam entry checks. Never store the camera frame or return descriptors."""

from base64 import b64decode
from binascii import Error as Base64Error
from io import BytesIO

import numpy as np
from PIL import Image


def _camera_image(frame: str) -> np.ndarray:
    if not isinstance(frame, str) or not frame or len(frame) > 600_000:
        raise ValueError("Capture a fresh camera image to verify your face.")
    try:
        with Image.open(BytesIO(b64decode(frame, validate=True)), formats=["JPEG"]) as image:
            if min(image.size) < 96 or max(image.size) > 800:
                raise ValueError("Invalid frame size")
            return np.array(image.convert("RGB"))
    except (OSError, ValueError, Base64Error, Image.DecompressionBombError) as error:
        raise ValueError("The camera image could not be read. Please try again.") from error


def verify_exam_face(profile, frame: str) -> None:
    """Compare only against the signed-in student's server-side enrollment."""
    from src.pipelines.face_pipeline import FACE_MATCH_THRESHOLD, get_face_embeddings

    try:
        enrolled = np.asarray(profile, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        enrolled = None
    if (enrolled is None or enrolled.shape != (128,) or not np.isfinite(enrolled).all()
            or not enrolled.any()):
        raise PermissionError("Your face profile is unavailable. Ask your teacher to check your registration.")
    encodings = get_face_embeddings(_camera_image(frame))
    if len(encodings) != 1:
        raise PermissionError("Keep only your face in view, look at the camera and try again.")
    observed = np.asarray(encodings[0], dtype=np.float64)
    if (observed.shape != (128,) or not np.isfinite(observed).all() or not observed.any()
            or np.linalg.norm(enrolled - observed) > FACE_MATCH_THRESHOLD):
        raise PermissionError("Face did not match the signed-in student. Check the lighting and try again.")
