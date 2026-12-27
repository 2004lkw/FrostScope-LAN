"""The image is fixed until Chromium, Playwright or the socket protocol changes."""

IMAGE = "0.10.0"
CONTEXT = b"FrostScope screenshot release v1\n"

try:
    from ._capture import RELEASE  # generated in signed builds
except ModuleNotFoundError:
    RELEASE = None
