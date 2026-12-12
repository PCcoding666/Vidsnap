"""Match explicit field/value checks and suggest evidence for free-form steps offline."""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from vidsnap.contracts import Evidence
from vidsnap.contracts.screen import (
    ScreenCitation,
    ScreenReport,
    ScreenStatus,
    ScreenStep,
    sensitive_line,
)

_LIST = re.compile(r"^(?:[-+*]|\d+[.)])\s+(?:\[[xX ]\]\s+)?(.+)$")
_SETTING = re.compile(
    r"^([\w .()/+-]{1,80}?)(?:\s*(?:[:=]|设置为|设为)\s*|\s+is set to\s+)(.*)$", re.I
)
_NUMBER = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(ms|s|min|h|px|%|MB|GB|MB/s|次|秒|毫秒)?$")
_IDENTIFIER = re.compile(r"[a-zA-Z][\w.%-]*(?:-[\w.]+)*$")
_WORD = re.compile(r"[a-z0-9_]+|[\u3400-\u9fff]+")
_MARKUP = str.maketrans({c: chr(92) + c for c in "\\[]()*_`#~|!"})


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def check_steps(steps: Sequence[str]) -> list[str]:
    """Use bounded, single-line text. Never accept obvious credential assignments."""
    if isinstance(steps, str) or not 1 <= len(steps) <= 100:
        raise ValueError("Provide 1 to 100 steps.")
    clean = []
    for raw in steps:
        step = raw.strip()
        if len(step) >= 2 and step.startswith("`") and step.endswith("`"):
            step = step[1:-1].strip()
        if not 1 <= len(step) <= 500 or not step.isprintable():
            raise ValueError("Each step must be one printable line of 1 to 500 characters.")
        if sensitive_line(_normalize(step)):
            raise ValueError("Remove sensitive settings before processing.")
        clean.append(step)
    return clean


def markdown_steps(text: str) -> list[str]:
    """Prefer a Markdown list. Plain lists may also have one field per line."""
    if len(text.encode("utf-8")) > 65_536:
        raise ValueError("The checklist must be at most 64 KiB.")
    plain, listed = [], []
    fenced = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(("```", "~~~")):
            fenced = not fenced
        elif line and not fenced and not line.startswith("#"):
            if match := _LIST.match(line):
                listed.append(match[1])
            else:
                plain.append(line)
    return check_steps(listed or plain)


def _setting(line: str) -> tuple[str, str] | None:
    match = _SETTING.fullmatch(line)
    if match and (key := match[1].strip()):
        return key.casefold(), match[2].strip()
    return None


def _value(raw: str) -> tuple[str, str] | None:
    """Keep signs, decimals, versions and units. Never use a substring as a value."""
    if number := _NUMBER.fullmatch(raw):
        integer, _, fraction = number[1].lstrip("+").partition(".")
        fraction = fraction.rstrip("0")
        return integer + ("." + fraction if fraction else ""), number[2] or ""
    if _IDENTIFIER.fullmatch(raw):
        return raw, ""
    return None


def _words(value: str) -> set[str]:
    return set(_WORD.findall(value.casefold())) - {"the", "a", "an", "to", "on", "is"}


@dataclass(frozen=True)
class _Reading:
    citation: ScreenCitation
    setting: tuple[str, str] | None
    words: set[str]


def _readings(frames: list[Evidence], synthetic: bool) -> list[_Reading]:
    lines = []
    for frame in sorted(frames, key=lambda item: item.start_seconds):
        for raw in (frame.content or "").splitlines()[:160]:
            text = _normalize(raw)
            if not text or len(text) > 500 or not text.isprintable() or sensitive_line(text):
                continue
            citation = ScreenCitation(
                evidence_id=frame.id,
                seconds=frame.start_seconds,
                text=text,
                image=None if synthetic else f"images/{frame.id}.jpg",
            )
            lines.append(_Reading(citation, _setting(text), _words(text)))
    return lines


def _suggestions(wanted: str, lines: list[_Reading]) -> list[ScreenCitation]:
    """Require all meaningful terms. A lone shared verb rarely identifies a step."""
    wanted = re.sub(r"^(?:click|select|open|choose|press)\s+", "", wanted, flags=re.I)
    terms = _words(wanted)
    compact = wanted.replace(" ", "").casefold()
    cjk = re.search(r"[\u3400-\u9fff]", wanted)
    candidates: list[tuple[float, ScreenCitation]] = []
    for item in lines:
        text = item.citation.text.casefold()
        if compact == text.replace(" ", ""):
            score = 3.0
        elif cjk and wanted.casefold() in text:
            score = 2.0
        elif terms and terms.issubset(item.words):
            score = len(terms) / len(item.words)
        else:
            continue
        candidates.append((score, item.citation))
    selected: list[ScreenCitation] = []
    for _, cite in sorted(candidates, key=lambda pair: -pair[0]):
        if all(
            cite.evidence_id != other.evidence_id and cite.text != other.text for other in selected
        ):
            selected.append(cite)
        if len(selected) == 3:
            break
    return selected


def _check(step: str, lines: list[_Reading]) -> ScreenStep:
    wanted = _normalize(step)
    claim = _setting(wanted)
    expected = _value(claim[1]) if claim else None
    readings = [
        (_value(line.setting[1]), line.citation)
        for line in lines
        if claim and line.setting and line.setting[0] == claim[0]
    ]
    if not readings:
        suggestions = _suggestions(claim[0] if claim else wanted, lines)
        return ScreenStep(
            step=step, status="review" if suggestions else "unseen", citations=suggestions
        )

    status: ScreenStatus = "review"
    transitions: list[ScreenCitation] = []
    ambiguous = False
    previous = None
    for value, citation in readings:
        if value is None:
            ambiguous = True
        if transitions and value == previous:
            continue
        transitions.append(citation)
        previous = value
    simultaneous = any(
        a[0] != b[0] and a[1].seconds == b[1].seconds for a, b in zip(readings, readings[1:])
    )
    observed = readings[0][0]
    if expected and observed and not ambiguous and not simultaneous:
        if len(transitions) > 1:
            status = "changed"
        elif bool(expected[1]) == bool(observed[1]):
            status = "match" if expected == observed else "conflict"
    if len(transitions) > 3:
        transitions = [*transitions[:2], transitions[-1]]
    return ScreenStep(step=step, status=status, citations=transitions)


def align_steps(
    steps: Sequence[str], evidence: Sequence[Evidence], *, synthetic: bool = False
) -> ScreenReport:
    """Cite recorded screen lines only. No inference from speech, filenames or missing text."""
    checked = check_steps(steps)
    frames = [e for e in evidence if e.modality == "frame" and (synthetic or e.artifact_path)]
    if len(frames) > 96 or len({e.id for e in frames}) != len(frames):
        raise ValueError("Use at most 96 distinct frame IDs.")
    lines = _readings(frames, synthetic)
    rows = [_check(step, lines) for step in checked]
    return ScreenReport(
        synthetic=synthetic,
        frame_count=len(frames),
        steps=rows,
        all_matched=all(row.status == "match" for row in rows),
    )


def demo_screen() -> ScreenReport:
    """Run the real matcher on two explicitly fictional screen readings."""
    frames = [
        Evidence(
            id=f"frame-{i:03d}", start_seconds=t, end_seconds=t, modality="frame", content=text
        )
        for i, t, text in [(1, 2.5, "Mode: fast"), (2, 8.0, "Retries: 5")]
    ]
    return align_steps(["Mode=fast", "Retries=3", "Region=west"], frames, synthetic=True)


def _plain(value: str) -> str:
    return html.escape(value, quote=False).translate(_MARKUP)


def render_markdown(report: ScreenReport) -> str:
    title = "VidSnap · Synthetic demo" if report.synthetic else "VidSnap · Screen evidence"
    lines = [
        f"# {title}",
        "",
        f"{report.frame_count} sampled frames. Check the images before acting. "
        "Unseen means no candidate was found in this sample.",
        "",
    ]
    for index, row in enumerate(report.steps, 1):
        lines.extend([f"## {index}. {_plain(row.step)} · {row.status}", ""])
        for cite in row.citations:
            ms = round(cite.seconds * 1000)
            stamp = f"{ms // 60000:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"
            lines.extend([f"`{stamp}` {_plain(cite.text)}", ""])
            if cite.image:
                lines.extend([f"![{cite.evidence_id}]({cite.image})", ""])
    return "\n".join(lines)
