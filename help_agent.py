"""Zero-model Help Agent with 4 predefined questions, exact answers, and unmatched fallback."""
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

UNMATCHED_ANSWER = (
    "The relevant answer is not in our database, so please select a question below."
)

_STOP_WORDS = {
    "a", "an", "and", "any", "are", "be", "can", "do", "for", "how", "i", "if",
    "in", "is", "it", "kind", "make", "my", "of", "on", "or", "please", "the",
    "this", "to", "we", "what", "which", "will", "with", "you", "your",
}


def _faq_items() -> list[dict]:
    """Return the 4 predefined Help Agent questions and default answers."""
    hr_notice = config.get_hr_notice()
    return [
        {
            "id": "what_is_studio",
            "category": "Question 1 · Studio",
            "question": "What is this HK DigiVerse AI Studio?",
            "keywords": [
                "hk digiverse", "digiverse", "hkdgsr", "ai studio", "studio",
            ],
            "answer": (
                "HK DigiVerse AI Studio is an internal AI media creation studio where you can generate "
                "high-detail AI Photos (PNG) and smooth recorded Videos (up to 10-second WebM clips) "
                "from text prompts or reference images.\n\n"
                "It provides Photo & Video mode selection, a live run queue with Stop and Edit controls, "
                "a searchable Gallery, Recent Prompts history, and Black/White themes."
            ),
            "quick_action": None,
        },
        {
            "id": "how_to_make_video",
            "category": "Question 2 · Video",
            "question": "How to make a video?",
            "keywords": [
                "video", "webm", "10 seconds", "10s", "minutes", "video length", "fps",
            ],
            "answer": (
                "How to Make a Video:\n"
                "1. How to enter the prompt: Click Video in the Mode bar above the prompt box. "
                "When the prompt box is empty, an editable sharp 10-second video prompt is filled in "
                "automatically—customize the scene, motion, lighting, and camera movement (or attach a reference photo).\n"
                "2. How many minutes/seconds it creates: Videos are created in seconds, NOT minutes — "
                "you can choose Auto, 3s, 5s, 8s, or 10s, and the maximum video length is strictly 10 seconds "
                "(0.17 minutes, never more).\n"
                "3. What kind of video we create: A smooth recorded WebM (VP8) motion clip at 12 FPS "
                "(up to 768px max side, up to 120 frames). While generating, you can click Stop or Edit anytime."
            ),
            "quick_action": {
                "label": "Use sharp 10s Video prompt",
                "media_type": "video",
                "duration_sec": "10",
                "prompt": SHARP_10S_VIDEO_PROMPT,
            },
        },
        {
            "id": "how_to_create_image",
            "category": "Question 3 · Image",
            "question": "How to create an image?",
            "keywords": [
                "image", "photo", "picture", "png", "flux", "aspect ratio", "1024",
            ],
            "answer": (
                "How to Create an Image:\n"
                "1. Keep Photo selected in the Mode bar (selected by default), optionally click + to attach a "
                "reference photo, write your prompt, and press Enter or click Generate.\n\n"
                "Which Types of Prompts to Enter in the System:\n"
                "• Descriptive Scene Prompts: Combine Subject + Action + Setting + Lighting + Camera/Lens + Style "
                "(e.g., \"Editorial studio portrait of a watchmaker in warm tungsten workshop lighting, shallow depth of field, 85mm lens, crisp textures, 16:9\").\n"
                "• Size & Ratio Hints: The system automatically reads hints like 16:9, portrait, landscape, or 512x1024 "
                "(default is 1024x1024).\n"
                "• Reference Image Prompts: When you attach a reference photo, the system extracts its lighting, color mood, "
                "contrast, and texture cues into the prompt automatically."
            ),
            "quick_action": {
                "label": "Try sample Image prompt",
                "media_type": "photo",
                "prompt": SAMPLE_PHOTO_PROMPT,
            },
        },
        {
            "id": "hr_support",
            "category": "Question 4 · HR Support",
            "question": "If you feel any kind of problem in this application, then please reach out to HR.",
            "keywords": [
                "hr", "problem", "issue", "not working", "error", "bug", "crash", "broken", "reach out", "contact",
            ],
            "answer": (
                f"{hr_notice}\n\n"
                "If you face any problem in HK DigiVerse AI Studio—such as the Photo or Video model not working, "
                "loading/memory errors, failed generations, or login/account issues—please reach out to HR so our team can fix it."
            ),
            "quick_action": None,
        },
    ]


def list_faqs() -> dict:
    """Return the 4 predefined Help Agent questions and HR notice without any AI model."""
    return {
        "mode": "predefined",
        "model": None,
        "input_locked_by_default": True,
        "hr_contact": config.HR_SUPPORT_CONTACT,
        "hr_email": config.HR_SUPPORT_EMAIL,
        "hr_notice": config.get_hr_notice(),
        "sharp_video_prompt": SHARP_10S_VIDEO_PROMPT,
        "faqs": _faq_items(),
    }


def answer_question(question_id: str = "", query: str = "") -> dict:
    """Return the exact predefined answer by FAQ id or strict keyword match (no AI model)."""
    items = _faq_items()
    id_aliases = {
        "video_guide": "how_to_make_video",
        "video_spec": "how_to_make_video",
        "how_first_video": "how_to_make_video",
        "photo_guide": "how_to_create_image",
        "how_first_image": "how_to_create_image",
        "photo_work": "how_to_create_image",
        "best_photo_prompts": "how_to_create_image",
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

    # Exact question text match
    for item in items:
        if raw_query == item["question"].strip().lower():
            return {
                "matched": True,
                "hr_notice": config.get_hr_notice(),
                **item,
            }

    tokens = set(re.findall(r"[a-z0-9]+", raw_query)) - _STOP_WORDS
    best_item = None
    best_score = 0

    for item in items:
        score = 0
        q_lower = item["question"].lower()
        if len(raw_query) >= 8 and raw_query in q_lower:
            score += 8
        for kw in item["keywords"]:
            if kw in raw_query:
                score += 4 + len(kw.split())
        q_tokens = set(re.findall(r"[a-z0-9]+", q_lower)) - _STOP_WORDS
        score += 2 * len(tokens & q_tokens)
        if score > best_score:
            best_score = score
            best_item = item

    if best_item is not None and best_score >= 3:
        return {
            "matched": True,
            "hr_notice": config.get_hr_notice(),
            **best_item,
        }

    return {
        "matched": False,
        "id": "unmatched",
        "category": "Not in Database",
        "question": query.strip(),
        "answer": UNMATCHED_ANSWER,
        "quick_action": None,
        "hr_notice": config.get_hr_notice(),
    }
