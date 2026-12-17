"""Zero-model Help Agent with predefined questions, consistent answers, and HR support guidance."""
import re

import config

SHARP_10S_VIDEO_PROMPT = (
    "Cinematic 10-second smooth tracking shot of glowing neon reflections on rain-slicked "
    "city streets at night, crisp textures, dynamic lighting, 16:9"
)

SAMPLE_PHOTO_PROMPT = (
    "Editorial studio portrait of a watchmaker in warm tungsten workshop lighting, "
    "shallow depth of field, crisp metal and leather textures, 16:9"
)


def _faq_items() -> list[dict]:
    """Build the ordered list of predefined Help Agent Q&A items."""
    hr_notice = config.get_hr_notice()
    return [
        {
            "id": "what_is_studio",
            "category": "Overview",
            "question": "What is HK DigiVerse AI Studio?",
            "keywords": [
                "hk digiverse", "hkdgsr", "studio", "what is this", "about", "overview", "app",
            ],
            "answer": (
                "HK DigiVerse AI Studio is an internal AI media studio for generating high-detail "
                "Photos (PNG) and smooth recorded Videos (up to 10-second WebM clips) from text "
                "prompts or reference images. It includes a live run queue where you can Stop or "
                "Edit active jobs, a searchable Gallery, Recent Prompts history, and Black/White themes."
            ),
            "quick_action": None,
        },
        {
            "id": "how_to_select_mode",
            "category": "Controls",
            "question": "How can users select how this model works (Photo vs Video & Length)?",
            "keywords": [
                "select", "mode", "choose", "switch", "photo or video", "length", "auto", "how to use",
            ],
            "answer": (
                "Above the prompt box, use the Mode toggle to choose Photo (default) or Video:\n"
                "• Photo mode: Generates a single high-resolution PNG image.\n"
                "• Video mode: Reveals the Length selector (Auto, 3s, 5s, 8s, or 10s — max 10 seconds) "
                "and loads an editable sharp 10-second video prompt if the box is empty.\n"
                "• Optional Reference Photo: Click the + button to attach an image so the model "
                "matches its lighting, color mood, and visual traits."
            ),
            "quick_action": None,
        },
        {
            "id": "how_first_image",
            "category": "Getting Started",
            "question": "How do I create my first image?",
            "keywords": [
                "first image", "first photo", "create image", "make photo", "generate photo", "start photo",
            ],
            "answer": (
                "To create your first Photo:\n"
                "1. Make sure Photo is selected in the Mode bar (it is selected by default).\n"
                "2. (Optional) Click + to attach a reference photo.\n"
                "3. Describe what you want in the prompt box — you can include orientation or size "
                "hints like 16:9, portrait, or 1024x512.\n"
                "4. Press Enter or click the Send arrow to generate. Your result appears in the feed "
                "and is saved automatically to Gallery."
            ),
            "quick_action": {
                "label": "Try sample photo prompt",
                "media_type": "photo",
                "prompt": SAMPLE_PHOTO_PROMPT,
            },
        },
        {
            "id": "how_first_video",
            "category": "Getting Started",
            "question": "How do I create my first video (and stop or edit during it)?",
            "keywords": [
                "first video", "create video", "make video", "stop", "edit", "cancel", "during",
            ],
            "answer": (
                "To create your first Video:\n"
                "1. Click Video in the Mode bar — a sharp 10-second starter prompt appears automatically "
                "(when the box is empty) so you can customize and edit it right away.\n"
                "2. Choose Length (Auto, 3s, 5s, 8s, or 10s). Maximum video length is strictly 10 seconds.\n"
                "3. Click Generate. While it is queued or synthesizing, you can click Stop to cancel, "
                "Edit to cancel and bring your prompt back into the editor, or Switch to Photo."
            ),
            "quick_action": {
                "label": "Use sharp 10s video prompt",
                "media_type": "video",
                "duration_sec": "10",
                "prompt": SHARP_10S_VIDEO_PROMPT,
            },
        },
        {
            "id": "photo_work",
            "category": "Photo Model",
            "question": "What is the specific work of Photo, and how does the model generate photos?",
            "keywords": [
                "specific work", "work of photo", "how photo", "how photos", "how this model", "generate photos", "flux",
            ],
            "answer": (
                "Photo mode runs the FLUX.2 Klein diffusion pipeline:\n"
                "• Prompt & Size: Reads your prompt and auto-selects resolution (1024x1024 default, "
                "1344x768 landscape, 768x1344 portrait, or custom ratios within GPU limits).\n"
                "• Reference Blending: If a reference photo is attached, visual cues (lighting, color "
                "tones, contrast, and texture) are organized into the final prompt without loading a "
                "heavy vision model.\n"
                "• Output & Safety: Runs 4 fast denoising steps (or 40 on base), automatically retries "
                "at a smaller size if GPU VRAM is tight, and saves the PNG to your Gallery."
            ),
            "quick_action": None,
        },
        {
            "id": "photo_time",
            "category": "Timing",
            "question": "How much time does the model take to generate photos?",
            "keywords": [
                "how much time", "how long", "time", "speed", "seconds", "minutes", "fast", "slow",
            ],
            "answer": (
                "Photo generation time depends on your hardware:\n"
                "• GPU server (15 GB+ VRAM, e.g., T4 / L4 / A10): Typically ~15 to 60 seconds per photo.\n"
                "• CPU-only PC: Several minutes per photo (requires 16 GB+ system RAM).\n"
                "• Preview mode (MOCK_MODEL=1): ~1 second for quick UI and workflow testing."
            ),
            "quick_action": None,
        },
        {
            "id": "best_photo_prompts",
            "category": "Prompt Guide",
            "question": "Which types of prompts give the best quality photos?",
            "keywords": [
                "which types of prompts", "best quality", "best prompt", "good prompt", "quality", "tips", "examples",
            ],
            "answer": (
                "For the sharpest photo results, structure your prompt with 5 clear elements:\n"
                "1. Subject & Action: Be concrete (e.g., 'watchmaker repairing a brass chronograph').\n"
                "2. Setting: Where the scene happens ('warm sunlit wooden workshop').\n"
                "3. Lighting & Mood: ('soft window rim light, high midtone contrast').\n"
                "4. Camera & Framing: ('85mm lens, shallow depth of field, centered close-up').\n"
                "5. Aspect Ratio Hint: Add '16:9', 'portrait', or '1024x1024' at the end."
            ),
            "quick_action": {
                "label": "Load high-quality photo prompt",
                "media_type": "photo",
                "prompt": SAMPLE_PHOTO_PROMPT,
            },
        },
        {
            "id": "video_spec",
            "category": "Video Spec",
            "question": "What is the specification of video, and how much time does it take?",
            "keywords": [
                "specification", "spec", "video spec", "10 seconds", "10s", "fps", "webm", "frames", "video length", "video time",
            ],
            "answer": (
                "Predefined Video Specification:\n"
                "• Maximum Length: Strictly 10 seconds max (not more). You can choose Auto, 3s, 5s, "
                "8s, or 10s; any duration above 10s written in a prompt or request is capped at 10.0s.\n"
                "• Format & Frame Rate: Recorded WebM (VP8) at 12 FPS (up to 120 frames for 10s), "
                "scaled up to 768px max side with even pixel dimensions for smooth browser playback.\n"
                "• Generation Time: First renders the base keyframe via FLUX.2 Klein (~15–60s on GPU; "
                "longer on CPU), then encodes the 10s motion clip (~1–3s).\n"
                "• Live Editing: You can click Stop, Edit, or Switch to Photo anytime while generating."
            ),
            "quick_action": {
                "label": "Use sharp 10s video prompt",
                "media_type": "video",
                "duration_sec": "10",
                "prompt": SHARP_10S_VIDEO_PROMPT,
            },
        },
        {
            "id": "hr_support",
            "category": "Support & HR",
            "question": "Model not working or facing a problem? Whom should I contact?",
            "keywords": [
                "hr", "problem", "issue", "not working", "broken", "error", "help", "support", "contact", "fail", "crash",
            ],
            "answer": (
                f"{hr_notice}\n\n"
                "Common cases to report to HR:\n"
                "• The AI model fails to load, stays unavailable, or shows an out-of-RAM/GPU error.\n"
                "• Photo or Video generation keeps failing or produces unexpected errors.\n"
                "• Account, login, or access issues."
            ),
            "quick_action": None,
        },
    ]


def list_faqs() -> dict:
    """Return all predefined Help Agent questions and HR notice without any AI model."""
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
    qid = (question_id or "").strip().lower()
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
        "category": "Support & HR",
        "question": query.strip(),
        "answer": (
            "Please select one of the predefined Help Agent questions above (Studio overview, "
            "How to select Photo/Video, First Image, First Video, Photo workflow & timing, "
            "Best photo prompts, or Video 10s specification).\n\n"
            f"{config.get_hr_notice()}"
        ),
        "quick_action": None,
        "hr_notice": config.get_hr_notice(),
    }
