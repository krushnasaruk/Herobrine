"""Spoken prompts for phone calls in English, Hindi, and Marathi.

Hindi and Marathi verbs are feminine to match the voices in twiml.py.
"""

from __future__ import annotations

from app.models.enums import Language

_EN, _HI, _MR = Language.EN, Language.HI, Language.MR

# Key numbers match parse_language_input, which WhatsApp also uses.
GREETING: tuple[tuple[Language, str], ...] = (
    (
        _MR,
        "नमस्कार. तक्रार सेतू, नांदेड जिल्हा. मी एक स्वयंचलित सहाय्यिका आहे. मराठीसाठी तीन दाबा.",
    ),
    (_HI, "हिंदी के लिए दो दबाएँ।"),
    (_EN, "This is the TakrarSetu automated assistant. For English, press one."),
)

ERROR: tuple[tuple[Language, str], ...] = (
    (_MR, "क्षमस्व, तांत्रिक अडचण आली आहे. कृपया थोड्या वेळाने पुन्हा फोन करा."),
    (_HI, "क्षमा करें, तकनीकी समस्या आई है। कृपया थोड़ी देर बाद फिर फ़ोन करें।"),
    (_EN, "Sorry, we have a technical problem. Please call again in a little while."),
)

DESCRIBE: dict[Language, str] = {
    _EN: (
        "Please tell me your complaint and where the problem is. "
        "To hear the status of your earlier complaints, press two."
    ),
    _HI: (
        "कृपया अपनी शिकायत बताइए और यह भी बताइए कि समस्या कहाँ है। "
        "पहले की शिकायतों की स्थिति जानने के लिए दो दबाएँ।"
    ),
    _MR: (
        "कृपया तुमची तक्रार सांगा आणि समस्या कुठे आहे तेही सांगा. "
        "आधीच्या तक्रारींची स्थिती ऐकण्यासाठी दोन दाबा."
    ),
}

REPHRASE: dict[Language, str] = {
    _EN: "I could not tell which department should handle this. Please explain it in other words.",
    _HI: "मैं समझ नहीं पाई कि यह किस विभाग की शिकायत है। कृपया इसे दूसरे शब्दों में बताइए।",
    _MR: "ही तक्रार कोणत्या विभागाची आहे ते समजले नाही. कृपया वेगळ्या शब्दांत सांगा.",
}

ASK_LOCATION: dict[Language, str] = {
    _EN: "Where is the problem? Please say the village or area and a nearby landmark.",
    _HI: "समस्या कहाँ है? कृपया गाँव या इलाका और पास की कोई पहचान बताइए।",
    _MR: "समस्या कुठे आहे? कृपया गाव किंवा परिसर आणि जवळची खूण सांगा.",
}

NOT_HEARD: dict[Language, str] = {
    _EN: "Sorry, I did not get that.",
    _HI: "माफ़ कीजिए, मैं समझ नहीं पाई।",
    _MR: "माफ करा, मला समजले नाही.",
}

ONE_MOMENT: dict[Language, str] = {
    _EN: "One moment please.",
    _HI: "कृपया एक क्षण रुकिए।",
    _MR: "कृपया एक क्षण थांबा.",
}

GOODBYE: dict[Language, str] = {
    _EN: "No complaint was registered in this call. Please call again. Goodbye.",
    _HI: "इस कॉल में कोई शिकायत दर्ज नहीं हुई। कृपया फिर फ़ोन करें। नमस्ते।",
    _MR: "या कॉलमध्ये कोणतीही तक्रार नोंदवली गेली नाही. कृपया पुन्हा फोन करा. नमस्कार.",
}

CANCELLED: dict[Language, str] = {
    _EN: "Your complaint was cancelled. Nothing was registered. Goodbye.",
    _HI: "आपकी शिकायत रद्द कर दी गई है। कुछ भी दर्ज नहीं हुआ। नमस्ते।",
    _MR: "तुमची तक्रार रद्द केली आहे. काहीही नोंदवले नाही. नमस्कार.",
}

CANNOT_REGISTER: dict[Language, str] = {
    _EN: (
        "Sorry, we could not register your complaint by phone right now. "
        "Please call again later or use the TakrarSetu website."
    ),
    _HI: (
        "क्षमा करें, अभी फ़ोन पर आपकी शिकायत दर्ज नहीं हो सकी। "
        "कृपया बाद में फ़ोन करें या तक्रार सेतू वेबसाइट का उपयोग करें।"
    ),
    _MR: (
        "क्षमस्व, सध्या फोनवर तुमची तक्रार नोंदवता आली नाही. "
        "कृपया नंतर फोन करा किंवा तक्रार सेतू संकेतस्थळ वापरा."
    ),
}

STATUS_NUMBER_HIDDEN: dict[Language, str] = {
    _EN: "Your phone number is hidden, so I cannot look up earlier complaints.",
    _HI: "आपका फ़ोन नंबर छिपा हुआ है, इसलिए पहले की शिकायतें नहीं देखी जा सकतीं।",
    _MR: "तुमचा फोन क्रमांक लपवलेला आहे, त्यामुळे आधीच्या तक्रारी पाहता येत नाहीत.",
}

STATUS_NONE: dict[Language, str] = {
    _EN: "There are no complaints made by phone from this number.",
    _HI: "इस नंबर से फ़ोन पर कोई शिकायत दर्ज नहीं है।",
    _MR: "या क्रमांकावरून फोनद्वारे कोणतीही तक्रार नोंदवलेली नाही.",
}

SMS_FOLLOWS: dict[Language, str] = {
    _EN: "We are also sending it to you by SMS.",
    _HI: "हम इसे आपको एसएमएस से भी भेज रहे हैं।",
    _MR: "आम्ही तो तुम्हाला एसएमएसनेही पाठवत आहोत.",
}


def spell(complaint_id: str) -> str:
    """Separate every character so the voice reads the ID slowly."""
    return ", ".join(complaint_id.replace("-", ""))


def confirmation(
    language: Language,
    *,
    category: str,
    location: str,
    words: str,
    officer_will_sort: bool,
) -> str:
    """Read the draft back in the caller's own words and offer the three keys."""
    if officer_will_sort:
        department = {
            _EN: "An officer will choose the right department.",
            _HI: "सही विभाग एक अधिकारी चुनेंगे।",
            _MR: "योग्य विभाग एक अधिकारी निवडतील.",
        }[language]
    else:
        department = {
            _EN: f"Category: {category}.",
            _HI: f"श्रेणी: {category}।",
            _MR: f"प्रवर्ग: {category}.",
        }[language]
    return {
        _EN: (
            f"Please check your complaint. {department} Place: {location}. You said: {words}. "
            "To submit, press one. To say it again, press two. To cancel, press three."
        ),
        _HI: (
            f"कृपया अपनी शिकायत जाँच लें। {department} स्थान: {location}। आपने कहा: {words}। "
            "दर्ज करने के लिए एक दबाएँ। फिर से बताने के लिए दो दबाएँ। रद्द करने के लिए तीन दबाएँ।"
        ),
        _MR: (
            f"कृपया तुमची तक्रार तपासा. {department} ठिकाण: {location}. तुम्ही म्हणालात: {words}. "
            "नोंदवण्यासाठी एक दाबा. पुन्हा सांगण्यासाठी दोन दाबा. रद्द करण्यासाठी तीन दाबा."
        ),
    }[language]


def registered(language: Language, complaint_id: str, *, sms_follows: bool) -> str:
    """Give the complaint ID twice before the call ends."""
    code = spell(complaint_id)
    sms = f"{SMS_FOLLOWS[language]} " if sms_follows else ""
    return {
        _EN: (
            f"Your complaint is registered. Your complaint number is {code}. "
            f"I will repeat it: {code}. {sms}Thank you. Goodbye."
        ),
        _HI: (
            f"आपकी शिकायत दर्ज हो गई है। आपका शिकायत नंबर है {code}। "
            f"मैं फिर से बताती हूँ: {code}। {sms}धन्यवाद। नमस्ते।"
        ),
        _MR: (
            f"तुमची तक्रार नोंदवली आहे. तुमचा तक्रार क्रमांक आहे {code}. "
            f"पुन्हा सांगते: {code}. {sms}धन्यवाद. नमस्कार."
        ),
    }[language]


def status_line(
    language: Language, *, complaint_id: str, category: str | None, status: str
) -> str:
    """Describe one earlier complaint. A protected complaint has no category."""
    about = f"{category}. " if category else ""
    label = {_EN: "Complaint", _HI: "शिकायत", _MR: "तक्रार"}[language]
    return f"{label} {spell(complaint_id)}. {about}{status}."
