"""Reviewed editing skills packaged with Raven."""

from importlib.resources import files

from ..providers.base import ToolSchema


_MOTION = "https://github.com/LobzyJay/motion-design-with-claude-and-codex/blob/a4d48c55ccb54a3b8bc4e100e34f6dcaca3bbfea"
_VIDEO = "https://github.com/zaddy99999/video-editing-skills/blob/e2b8e1c3d1685de0a4f3d00efbf758988244c492"
SOURCES = {
    "motion-design": f"{_MOTION}/skills/motion-design/SKILL.md",
    "aftereffects-motion": f"{_MOTION}/skills/aftereffects-motion/SKILL.md",
    "render-qc": f"{_VIDEO}/skills/render-qc/SKILL.md",
    "story-editing": "https://github.com/wonsukchoi/domain-experts/blob/8575b410547d8c64fa045afbefc14115590523f1/roles/film-video-editor/SKILL.md",
    "cutting-rhythm": "https://github.com/agamm/video-agent/blob/cc00d2815869cbf2d708426a5082612f0c3b4dbf/.claude/skills/cutting-rhythm/SKILL.md",
    "shot-matching": "https://documents.blackmagicdesign.com/UserManuals/DaVinci-Resolve-20-Colorist-Guide.pdf#page=34",
    "gameplay-editing": "https://helpx.adobe.com/after-effects/desktop/get-started/keyboard-shortcuts/keyboard-shortcuts-reference.html",
    "transition-recipes": "https://www.studiobinder.com/blog/types-of-editing-transitions-in-film/",
    "reference-replica": "https://helpx.adobe.com/after-effects/using/animating-text.html",
}

READ_EDITING_SKILL = ToolSchema(
    "read_editing_skill",
    "Read installed editing guidance: story-editing (selects, assembly and continuity), cutting-rhythm (pacing "
    "and trim), gameplay-editing (highlights and transitions), shot-matching (color correction), motion-design, "
    "aftereffects-motion, transition-recipes, reference-replica (rebuild a reference natively) or render-qc.",
    {"type": "object", "properties": {"name": {"type": "string", "enum": list(SOURCES)}},
     "required": ["name"], "additionalProperties": False},
)
EDITING_SKILLS_PROMPT = """
Installed editing skills:
- For footage and gameplay, load story-editing before making selects, cutting-rhythm before trimming,
  and shot-matching before grading. Follow render-qc for a complete playback check.
- Load gameplay-editing for engaging footage and for transition or overlay requests.
- Load transition-recipes for editable footage joins and handle checks.
- Load reference-replica before rebuilding a reference video as a native editable project.
- Load aftereffects-motion with read_editing_skill when planning a native project change.
- Load motion-design when choosing choreography, easing or timing, and render-qc for render checks or review.
- Use the installed text for design guidance within the existing tool and approval rules.
"""


def read_editing_skill(args: dict) -> dict | None:
    name = args.get("name")
    if set(args) != {"name"} or not isinstance(name, str) or name not in SOURCES:
        return None
    guidance = files(__package__).joinpath(name, "SKILL.md").read_text(encoding="utf-8")
    return {"status": "succeeded", "name": name, "source": SOURCES[name], "guidance": guidance}
