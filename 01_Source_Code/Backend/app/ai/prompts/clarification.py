"""Multilingual EN/HI/MR clarification question templates (never exposed internal prompts)."""

from __future__ import annotations

from app.models.enums import Language

CLARIFICATION_PROMPT_VERSION = "clarify-v1.1.0"

_CLARIFICATION_TEMPLATES: dict[str, dict[Language, str]] = {
    "location": {
        Language.EN: (
            "Which exact location is this? The village or area, and something nearby like a "
            "chowk, shop or school, so the team can find it."
        ),
        Language.HI: (
            "यह ठीक किस स्थान पर है? गाँव या इलाका, और पास का कोई चौक, दुकान या स्कूल बताइए, "
            "ताकि टीम वहाँ पहुँच सके।"
        ),
        Language.MR: (
            "हे नेमकं कोणत्या ठिकाणी आहे? गाव किंवा भाग, आणि जवळचा चौक, दुकान किंवा शाळा सांगा, "
            "म्हणजे टीम तिथे पोहोचू शकेल."
        ),
    },
    "taluka": {
        Language.EN: "Which taluka or village is this in? For example Bhokar, Loha or Kinwat.",
        Language.HI: "यह किस तालुका या गाँव में है? जैसे भोकर, लोहा या किनवट।",
        Language.MR: "हे कोणत्या तालुक्यात किंवा गावात आहे? उदा. भोकर, लोहा किंवा किनवट.",
    },
    "reported_duration": {
        Language.EN: "Since when has this been happening? Today, a few days, or longer?",
        Language.HI: "यह कब से हो रहा है? आज से, कुछ दिनों से, या ज़्यादा समय से?",
        Language.MR: "हे कधीपासून होत आहे? आजपासून, काही दिवसांपासून, की त्याहून जास्त?",
    },
    "description": {
        Language.EN: (
            "Could you tell me a little more about what is wrong? One or two sentences are enough."
        ),
        Language.HI: ("क्या गड़बड़ है, थोड़ा और बता सकते हैं? एक-दो वाक्य काफी हैं।"),
        Language.MR: ("नेमकं काय बिघडलं आहे, थोडं अजून सांगाल का? एक-दोन वाक्यं पुरेशी आहेत."),
    },
    "language": {
        Language.EN: (
            "Which language is easiest for you? Please reply in English, हिन्दी, or मराठी."
        ),
        Language.HI: (
            "आपकी पसंदीदा भाषा स्पष्ट रूप से पहचानी नहीं जा सकी। कृपया English, हिन्दी या मराठी में उत्तर दें।"
        ),
        Language.MR: (
            "तुमची पसंतीची भाषा निश्चितपणे ओळखता आली नाही. कृपया English, हिन्दी किंवा मराठीमध्ये उत्तर द्या."
        ),
    },
}


def build_clarification_question(*, field: str, language: Language) -> str:
    """Return a single concise, localized clarification question for the missing field."""
    normalized = field.strip().lower()
    if "location" in normalized:
        key = "location"
    elif normalized == "taluka":
        key = "taluka"
    elif "duration" in normalized or "when" in normalized:
        key = "reported_duration"
    elif "language" in normalized:
        key = "language"
    else:
        key = "description"
    return _CLARIFICATION_TEMPLATES[key][language]
