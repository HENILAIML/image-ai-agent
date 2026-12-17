"""Zero-model Help Agent with 4 predefined questions, instant answers, and HR support guidance."""
import re

import config

SHARP_10S_VIDEO_PROMPT = (
    "Cinematic 10-second smooth tracking shot of glowing neon reflections on rain-slicked "
    "city streets at night, crisp textures, dynamic lighting, 16:9"
)

SAMPLE_PHOTO_PROMPT = (
    "Editorial studio portrait of a watchmaker in warm tungsten workshop lighting, "
    "shallow depth of field, 85mm lens, crisp metal and leather textures, 16:9"
)


def _faq_items() -> list[dict]:
    """Return the 4 predefined Help Agent questions and consistent answers."""
    hr_notice = config.get_hr_notice()
    return [
        {
            "id": "what_is_studio",
            "category": "1 · Studio",
            "question": "What is this AI Studio?",
            "keywords": [
                "what is", "ai studio", "hk digiverse", "hkdgsr", "studio", "about", "overview", "select", "mode",
            ],
            "answer": (
                "This is HK DigiVerse AI Studio — an AI media studio for creating high-quality Photos (PNG) "
                "and smooth Videos (up to 10-second WebM clips) from text prompts or reference photos.\n\n"
                "How to use it:\n"
                "• Select Photo (default) or Video in the Mode bar above the prompt box.\n"
                "• Optionally click + to attach a reference photo.\n"
                "• Manage active runs in the live queue (Stop, Edit, or Switch mode anytime) and view saved creations in Gallery."
            ),
            "quick_action": None,
        },
        {
            "id": "photo_guide",
            "category": "2 · Photo",
            "question": "How does Photo generation work, and which prompts give the best quality?",
            "keywords": [
                "photo", "image", "first image", "quality", "best prompt", "which types", "how much time", "flux",
            ],
            "answer": (
                "How Photo Generation Works:\n"
                "• Model & Process: Uses FLUX.2 Klein to generate a PNG from your prompt (plus lighting, "
                "color, contrast, and texture traits if you attach a reference photo). Resolution is chosen "
                "automatically from your prompt (default 1024x1024, or hints like 16:9, portrait, 512x1024).\n"
                "• Generation Time: ~15–60 seconds on a 15 GB+ GPU server (several minutes on CPU; ~1s in Preview mode).\n\n"
                "Which Prompts Give Best Quality:\n"
                "Include Subject + Action + Setting + Lighting + Camera/Lens + Aspect Ratio:\n"
                "Example: \"Editorial studio portrait of a watchmaker in warm tungsten workshop lighting, "
                "shallow depth of field, 85mm lens, crisp metal and leather textures, 16:9\"."
            ),
            "quick_action": {
                "label": "Try best-quality Photo prompt",
                "media_type": "photo",
                "prompt": SAMPLE_PHOTO_PROMPT,
            },
        },
        {
            "id": "video_guide",
            "category": "3 · Video",
            "question": "How will Video be created, how many seconds long, and what is the specification?",
            "keywords": [
                "video", "first video", "10 seconds", "10s", "seconds", "length", "specification", "spec", "webm", "fps", "stop", "edit",
            ],
            "answer": (
                "How Video Generation Works & Specification:\n"
                "• Video Created: Produces a smooth WebM (VP8) video clip at 12 FPS (up to 768px max side, "
                "up to 120 frames) from your prompt or reference photo.\n"
                "• Length (Max 10 Seconds): Choose Auto, 3s, 5s, 8s, or 10s. Maximum video length is strictly "
                "10 seconds (not more) — any prompt asking for longer is capped at 10.0s.\n"
                "• Time & Live Edit/Stop: First generates the keyframe (~15–60s on GPU; longer on CPU) and "
                "encodes the clip (~1–3s). Clicking Video gives you an editable sharp 10s prompt, and you can "
                "click Stop or Edit anytime while generating."
            ),
            "quick_action": {
                "label": "Use sharp 10s Video prompt",
                "media_type": "video",
                "duration_sec": "10",
                "prompt": SHARP_10S_VIDEO_PROMPT,
            },
        },
        {
            "id": "hr_support",
            "category": "4 · Support",
            "question": "Facing any problem or model not working? Contact HR",
            "keywords": [
                "hr", "problem", "issue", "not working", "error", "fix", "contact", "help", "support", "fail", "broken",
            ],
            "answer": (
                f"{hr_notice} Please contact HR so we can fix the issue quickly.\n\n"
                "Contact HR if you face:\n"
                "• Photo or Video model fails to load, stays unavailable, or stops with an error.\n"
                "• Out-of-memory / server errors or unexpected output.\n"
                "• Account, login, or access issues."
            ),
            "quick_action": None,
        },
    ]


def list_faqs() -> dict:
    """Return the 4 predefined Help Agent questions and HR notice without any AI model."""
    return {
        "mode": "predefined",
        "model": None,
        "hr_contact": config.HR_SUPPORT_CONTACT,
        "hr_email": config.HR_SUPPORT_EMAIL,
        "hr_notice": config.get_hr_notice(),
        "sharp_video_prompt": SHARP_10S_VIDEO_PROMPT,
        "faqs": _faq_items(),
    }


def answer_question(question_id: str = "", query: str = "") -> dict:
    """Return the exact predefined answer by FAQ id or keyword match (no AI model)."""
    items = _faq_items()
    id_aliases = {
        "how_to_select_mode": "what_is_studio",
        "how_first_image": "photo_guide",
        "photo_work": "photo_guide",
        "photo_time": "photo_guide",
        "best_photo_prompts": "photo_guide",
        "how_first_video": "video_guide",
        "video_spec": "video_guide",
    }
    qid = (question_id or "").strip().lower()
    qid = id_aliases.get(qid, qid)
    if qid:
        for item in items:
            if item["id"] == qid:
                return {
                    "matched": True,
                    "hr_notice": config.get_hr_notice(),
                    **item,
                }

    raw_query = (query or "").strip().lower()
    if not raw_query:
        first = items[0]
        return {
            "matched": True,
            "hr_notice": config.get_hr_notice(),
            **first,
        }

    tokens = set(re.findall(r"[a-z0-9]+", raw_query))
    best_item = None
    best_score = 0

    for item in items:
        score = 0
        q_lower = item["question"].lower()
        if raw_query in q_lower:
            score += 8
        for kw in item["keywords"]:
            if kw in raw_query:
                score += 4 + len(kw.split())
        q_tokens = set(re.findall(r"[a-z0-9]+", q_lower))
        score += len(tokens & q_tokens)
        if score > best_score:
            best_score = score
            best_item = item

    if best_item is not None and best_score >= 2:
        return {
            "matched": True,
            "hr_notice": config.get_hr_notice(),
            **best_item,
        }

    return {
        "matched": False,
        "id": "hr_support",
        "category": "4 · Support",
        "question": query.strip(),
        "answer": (
            "Please select one of the 4 Help Agent questions (What is this AI Studio, Photo guide, "
            "Video 10s guide, or Contact HR).\n\n"
            f"{config.get_hr_notice()}"
        ),
        "quick_action": None,
        "hr_notice": config.get_hr_notice(),
    }
