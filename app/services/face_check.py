"""Checks that a reference photo shows exactly one clear, frontal face.

Uses OpenCV's Haar cascade (frontal faces). It is fast and runs on CPU, but it is
a heuristic: it misses side profiles and some hard lighting, and it can give
false positives. Rejected photos show the user a reason. Accepted photos are not
guaranteed to be good for lip-sync.
"""

from __future__ import annotations

# Variance of the Laplacian below this value means the image is probably blurry.
# This threshold is a starting point, not a measured constant. Tune it on real photos.
BLUR_THRESHOLD = 100.0
# A face must span at least this fraction of the shorter image side.
MIN_FACE_FRACTION = 0.2


def check_face(data: bytes) -> list[str]:
    import cv2
    import numpy as np

    gray = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return ["تعذر قراءة الصورة للتحقق من الوجه"]

    height, width = gray.shape
    min_side = min(height, width)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    if cascade.empty():
        # Without the cascade file every photo would look faceless. Fail loudly instead.
        raise RuntimeError("OpenCV cannot load haarcascade_frontalface_default.xml; reinstall opencv-python-headless")
    min_size = int(min_side * MIN_FACE_FRACTION)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_size, min_size))

    problems: list[str] = []
    if len(faces) == 0:
        problems.append("لم يُعثر على وجه أمامي واضح (تأكد أن الوجه ظاهر بالكامل ومواجه للكاميرا)")
    elif len(faces) > 1:
        problems.append("توجد أكثر من وجه في الصورة، والمطلوب وجه واحد فقط")

    if cv2.Laplacian(gray, cv2.CV_64F).var() < BLUR_THRESHOLD:
        problems.append("الصورة غير واضحة (ضبابية)")
    return problems
