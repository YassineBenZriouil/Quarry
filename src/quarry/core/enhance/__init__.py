"""Enhance: image pre-processing before OCR. OWNER: enhance agent.

Contract:

    apply(image: np.ndarray, options: EnhanceOptions) -> np.ndarray
    apply_with_report(image, options) -> tuple[np.ndarray, EnhanceReport]   # what was done,
                                                   # detected skew angle, rotation, scale
    detect_rotation(image) -> int          # 0/90/180/270 (tesseract OSD or heuristic)
    estimate_skew(image) -> float          # degrees

Pure OpenCV/numpy; must not mutate the input. Preset defaults live in
quarry.core.pipeline_types.PRESET_DEFAULTS; use EnhanceOptions.effective(flag).
"""
