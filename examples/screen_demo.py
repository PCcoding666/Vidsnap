"""Create an original nine-second local walkthrough for manual use. Requires [screen]."""

from pathlib import Path

PANELS = (
    ("Select deployment mode", "Mode: fast", "Workers: 2"),
    ("Review connection", "Timeout: 30 ms", "Retries: 5"),
    ("Apply changes", "Workers: 4", "Status: ready"),
)
CHECKLIST = """# Deployment checklist

- Mode=fast
- Retries=3
- Region=west
- Workers=2
- Apply changes
"""


def write_example(folder: Path) -> None:
    """Build a local example from text. Never read a user's screen or video."""
    folder.mkdir(mode=0o700)
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    path = folder / "workflow.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (1280, 720))
    if not writer.isOpened():
        raise RuntimeError("This OpenCV build needs an MP4 encoder.")
    try:
        for index, (heading, first, second) in enumerate(PANELS, 1):
            panel = Image.new("RGB", (1280, 720), "#edf0f5")
            draw = ImageDraw.Draw(panel)
            draw.rounded_rectangle((88, 60, 1192, 660), radius=20, fill="white")
            draw.text((150, 115), "Build settings", font=ImageFont.load_default(26), fill="#45546b")
            draw.text(
                (960, 115), f"Step 0{index} / 03", font=ImageFont.load_default(23), fill="#45546b"
            )
            draw.line((150, 180, 1130, 180), fill="#dbe1f1", width=2)
            draw.text((150, 216), heading, font=ImageFont.load_default(44), fill="#1d2838")
            for y, line in ((324, first), (424, second)):
                draw.rounded_rectangle((150, y, 850, y + 76), radius=12, fill="#f3f6fa")
                draw.text((175, y + 13), line, font=ImageFont.load_default(38), fill="#0d203e")
            draw.rounded_rectangle((150, 551, 385, 618), radius=10, fill="#1645be")
            draw.text((211, 565), "Continue", font=ImageFont.load_default(25), fill="white")
            frame = cv2.cvtColor(np.asarray(panel), cv2.COLOR_RGB2BGR)
            for _ in range(30):
                writer.write(frame)
    finally:
        writer.release()
    (folder / "guide.md").write_text(CHECKLIST, encoding="utf-8")


if __name__ == "__main__":
    try:
        write_example(Path("vidsnap-example"))
    except FileExistsError:
        raise SystemExit("vidsnap-example exists. Run this script in a fresh folder.") from None
    print("vidsnap verify vidsnap-example/workflow.mp4 --doc vidsnap-example/guide.md")
