"""Multilingual (English, Hindi, Marathi) Telegram prompts and formatters."""

from __future__ import annotations

import html
from collections.abc import Sequence
from typing import Literal

from app.models.complaint import ComplaintRecord
from app.models.enums import ComplaintStatus, Language, UrgencyLevel

LANGUAGE_NATIVE_NAMES: dict[Language, str] = {
    Language.EN: "English",
    Language.HI: "हिन्दी (Hindi)",
    Language.MR: "मराठी (Marathi)",
}

URGENCY_LABELS: dict[Language, dict[UrgencyLevel, str]] = {
    Language.EN: {
        UrgencyLevel.LOW: "Low",
        UrgencyLevel.NORMAL: "Normal",
        UrgencyLevel.HIGH: "High",
        UrgencyLevel.URGENT: "Urgent",
    },
    Language.HI: {
        UrgencyLevel.LOW: "कम (Low)",
        UrgencyLevel.NORMAL: "सामान्य (Normal)",
        UrgencyLevel.HIGH: "उच्च (High)",
        UrgencyLevel.URGENT: "अत्यावश्यक (Urgent)",
    },
    Language.MR: {
        UrgencyLevel.LOW: "कमी (Low)",
        UrgencyLevel.NORMAL: "सामान्य (Normal)",
        UrgencyLevel.HIGH: "उच्च (High)",
        UrgencyLevel.URGENT: "तातडीचे (Urgent)",
    },
}

STATUS_LABELS: dict[Language, dict[ComplaintStatus, str]] = {
    Language.EN: {
        ComplaintStatus.AWAITING_REVIEW: "Awaiting department review",
        ComplaintStatus.UNDER_REVIEW: "Under review",
        ComplaintStatus.CLARIFICATION_REQUESTED: "Clarification requested",
        ComplaintStatus.RESOLUTION_PROPOSED: "Resolution proposed",
        ComplaintStatus.RESOLVED: "Resolved",
        ComplaintStatus.REOPENED: "Reopened after dispute",
        ComplaintStatus.CLOSED: "Closed",
    },
    Language.HI: {
        ComplaintStatus.AWAITING_REVIEW: "संस्थागत समीक्षा की प्रतीक्षा में",
        ComplaintStatus.UNDER_REVIEW: "समीक्षाधीन",
        ComplaintStatus.CLARIFICATION_REQUESTED: "स्पष्टीकरण अपेक्षित",
        ComplaintStatus.RESOLUTION_PROPOSED: "समाधान प्रस्तावित",
        ComplaintStatus.RESOLVED: "समाधान हो गया",
        ComplaintStatus.REOPENED: "विवाद के बाद पुनः खोला गया",
        ComplaintStatus.CLOSED: "बंद",
    },
    Language.MR: {
        ComplaintStatus.AWAITING_REVIEW: "संस्थात्मक पुनरावलोकनाच्या प्रतीक्षेत",
        ComplaintStatus.UNDER_REVIEW: "पुनरावलोकन सुरू",
        ComplaintStatus.CLARIFICATION_REQUESTED: "स्पष्टीकरण मागितले आहे",
        ComplaintStatus.RESOLUTION_PROPOSED: "निराकरण प्रस्तावित",
        ComplaintStatus.RESOLVED: "निराकरण झाले",
        ComplaintStatus.REOPENED: "आक्षेपानंतर पुन्हा उघडली",
        ComplaintStatus.CLOSED: "बंद",
    },
}


def welcome_language_prompt() -> str:
    """Greet the citizen, say what the assistant does and ask for a language."""
    return (
        "Namaste 🙏 I am TakrarSetu, the complaint assistant for Nanded district.\n"
        "Tell me about a problem in your area and I will pass it to the right department.\n\n"
        "नमस्ते 🙏 मैं तकरारसेतु हूँ। अपने इलाके की समस्या बताइए, मैं उसे सही विभाग तक पहुँचाऊँगा।\n\n"
        "नमस्कार 🙏 मी तक्रारसेतू. तुमच्या भागातली समस्या सांगा, मी ती योग्य विभागाकडे पोहोचवतो.\n\n"
        "Which language is easiest for you? / कौन सी भाषा आसान रहेगी? / कोणती भाषा सोपी वाटेल?"
    )


def description_prompt(language: Language) -> str:
    """Invite the citizen to tell the problem in their own words."""
    prompts = {
        Language.EN: (
            "Sure, let us talk in English.\n\n"
            "What happened, and where? Tell me in your own words. You can type, or just send a "
            "voice note."
        ),
        Language.HI: (
            "ठीक है, हिन्दी में बात करते हैं।\n\n"
            "क्या हुआ है और कहाँ? अपने शब्दों में बताइए। लिख सकते हैं या वॉइस संदेश भेज सकते हैं।"
        ),
        Language.MR: (
            "ठीक आहे, मराठीत बोलूया.\n\n"
            "काय झालं आहे आणि कुठे? तुमच्या शब्दांत सांगा. लिहा किंवा व्हॉइस संदेश पाठवा."
        ),
    }
    return prompts[language]


def unsupported_message_type_prompt(language: Language) -> str:
    """Say which kinds of message the bot can read."""
    prompts = {
        Language.EN: (
            "Sorry, I cannot open that kind of message. "
            "Could you type it, or send a voice note, a photo or a video?"
        ),
        Language.HI: (
            "माफ़ कीजिए, मैं इस तरह का संदेश नहीं खोल सकता। "
            "क्या आप इसे लिखकर, या वॉइस संदेश, फोटो या वीडियो में भेज सकते हैं?"
        ),
        Language.MR: (
            "माफ करा, मला या प्रकारचा संदेश उघडता येत नाही. "
            "तुम्ही लिहून, किंवा व्हॉइस संदेश, फोटो किंवा व्हिडिओ पाठवू शकाल का?"
        ),
    }
    return prompts[language]


def validation_feedback(
    language: Language,
    *,
    error_code: str,
    min_length: int,
    max_length: int,
) -> str:
    """Ask again, in plain words, when a description or a place cannot be used."""
    if error_code.endswith("_too_long"):
        prompts = {
            Language.EN: (
                "That is a bit long for me. Could you shorten it? "
                f"(Between {min_length} and {max_length} characters.)"
            ),
            Language.HI: f"यह थोड़ा लंबा है। क्या आप इसे {max_length} अक्षरों से कम में बता सकते हैं?",
            Language.MR: f"हे थोडं मोठं आहे. {max_length} अक्षरांपेक्षा कमी शब्दांत सांगाल का?",
        }
        return prompts[language]
    if error_code in {"empty_description", "description_too_short"}:
        prompts = {
            Language.EN: (
                "Could you tell me a little more? For example: there has been no water in "
                f"our lane for three days. (Between {min_length} and {max_length} characters.)"
            ),
            Language.HI: (
                "थोड़ा और बताइए। जैसे: हमारी गली में तीन दिन से पानी नहीं आया है। "
                f"(कम से कम {min_length} अक्षर।)"
            ),
            Language.MR: (
                "थोडं अजून सांगाल का? उदा.: आमच्या गल्लीत तीन दिवसांपासून पाणी आलेलं नाही. "
                f"(किमान {min_length} अक्षरे.)"
            ),
        }
        return prompts[language]
    prompts = {
        Language.EN: (
            "I did not get the place. Could you name it once more? "
            "For example: near the bus stand, Shivaji Nagar, Nanded."
        ),
        Language.HI: ("मुझे जगह समझ नहीं आई। एक बार फिर बताइए? जैसे: बस स्टैंड के पास, शिवाजी नगर, नांदेड़।"),
        Language.MR: (
            "मला ठिकाण समजलं नाही. पुन्हा एकदा सांगाल का? उदा.: बस स्थानकाजवळ, शिवाजी नगर, नांदेड."
        ),
    }
    return prompts[language]


def category_prompt(language: Language) -> str:
    """Ask which kind of problem it is."""
    prompts = {
        Language.EN: "Which of these is closest to your problem? It tells me who to send it to.",
        Language.HI: "इनमें से आपकी समस्या के सबसे करीब क्या है? इससे पता चलेगा कि किसे भेजना है।",
        Language.MR: "यापैकी तुमच्या समस्येच्या सर्वात जवळचं काय आहे? त्यावरून कुणाला पाठवायचं ते कळेल.",
    }
    return prompts[language]


def location_prompt(language: Language) -> str:
    """Ask for the place with a concrete example."""
    prompts = {
        Language.EN: (
            "Where exactly is this? A nearby shop, chowk or bus stand helps the team find it.\n"
            "For example: near the bus stand, Shivaji Nagar, Nanded."
        ),
        Language.HI: (
            "यह ठीक किस जगह है? पास की दुकान, चौक या बस स्टैंड बताएँगे तो टीम को ढूँढने में आसानी होगी।\n"
            "जैसे: बस स्टैंड के पास, शिवाजी नगर, नांदेड़।"
        ),
        Language.MR: (
            "हे नेमकं कुठे आहे? जवळचं दुकान, चौक किंवा बस स्थानक सांगितलं तर टीमला शोधणं सोपं जाईल.\n"
            "उदा.: बस स्थानकाजवळ, शिवाजी नगर, नांदेड."
        ),
    }
    return prompts[language]


def urgency_prompt(language: Language) -> str:
    """Ask how urgent it feels to the citizen (non-binding preference)."""
    prompts = {
        Language.EN: "How urgent is it? If someone could get hurt, choose Urgent.",
        Language.HI: "यह कितना ज़रूरी है? अगर किसी को चोट लग सकती है, तो अत्यावश्यक चुनिए।",
        Language.MR: "हे किती तातडीचं आहे? कुणाला इजा होऊ शकत असेल तर तातडीचे निवडा.",
    }
    return prompts[language]


def review_card_message(
    *,
    language: Language,
    category_label: str,
    description: str,
    location: str,
    urgency: UrgencyLevel,
    ai_summary: str | None = None,
    requires_human_review: bool = False,
    identity_hiding_required: bool = False,
    staged_proofs: Sequence[str] = (),
) -> str:
    """Read the complaint back, HTML-safe, before the citizen agrees to send it."""
    words = {
        Language.EN: {
            "title": "Here is what I have. Is it right?",
            "problem": "Problem",
            "summary": "In short",
            "place": "Place",
            "type": "Type",
            "urgency": "Urgency",
            "proof": "Your proof",
            "review": "An officer will read this one personally.",
            "privacy": "Your identity will be kept confidential.",
            "end": (
                "Nothing is sent yet. Tap <b>Yes, send it</b> when it looks right, "
                "or <b>Change something</b>."
            ),
        },
        Language.HI: {
            "title": "मैंने यह लिखा है। क्या यह सही है?",
            "problem": "समस्या",
            "summary": "संक्षेप में",
            "place": "जगह",
            "type": "प्रकार",
            "urgency": "कितना ज़रूरी",
            "proof": "आपके सबूत",
            "review": "इसे एक अधिकारी खुद पढ़ेंगे।",
            "privacy": "आपकी पहचान गोपनीय रखी जाएगी।",
            "end": ("अभी कुछ भेजा नहीं गया है। सही लगे तो <b>हाँ, भेज दें</b> दबाएँ, या <b>कुछ बदलना है</b>।"),
        },
        Language.MR: {
            "title": "मी हे लिहून घेतलं आहे. बरोबर आहे का?",
            "problem": "समस्या",
            "summary": "थोडक्यात",
            "place": "ठिकाण",
            "type": "प्रकार",
            "urgency": "किती तातडीचं",
            "proof": "तुमचे पुरावे",
            "review": "एक अधिकारी हे स्वतः वाचतील.",
            "privacy": "तुमची ओळख गोपनीय ठेवली जाईल.",
            "end": (
                "अजून काहीही पाठवलेलं नाही. बरोबर असेल तर <b>हो, पाठवा</b> दाबा, "
                "किंवा <b>काही बदलायचं आहे</b>."
            ),
        },
    }[language]
    lines = [f"<b>{words['title']}</b>", ""]
    lines.append(f"<b>{words['problem']}:</b> {html.escape(description)}")
    if ai_summary and ai_summary.strip() != description.strip():
        lines.append(f"<b>{words['summary']}:</b> {html.escape(ai_summary)}")
    lines.append(f"<b>{words['place']}:</b> {html.escape(location)}")
    lines.append(f"<b>{words['type']}:</b> {html.escape(category_label)}")
    lines.append(f"<b>{words['urgency']}:</b> {html.escape(URGENCY_LABELS[language][urgency])}")
    if staged_proofs:
        proof_list = "; ".join(html.escape(p) for p in staged_proofs[:5])
        lines.append(f"<b>{words['proof']} ({len(staged_proofs)}):</b> {proof_list}")
    notes = [
        words[key]
        for key, wanted in (
            ("review", requires_human_review),
            ("privacy", identity_hiding_required),
        )
        if wanted
    ]
    if notes:
        lines.extend(["", " ".join(notes)])
    lines.extend(["", words["end"]])
    return "\n".join(lines)


def edit_field_prompt(language: Language) -> str:
    """Ask what the citizen wants to change."""
    prompts = {
        Language.EN: "No problem. What should I change?",
        Language.HI: "कोई बात नहीं। क्या बदलना है?",
        Language.MR: "काही हरकत नाही. काय बदलायचं आहे?",
    }
    return prompts[language]


def completion_message(
    language: Language,
    complaint_id: str,
    *,
    attached_proof_count: int = 0,
) -> str:
    """Confirm the complaint, give its number and say what happens next."""
    safe_id = html.escape(complaint_id)
    count = attached_proof_count
    proof_en = f"\nI have added your proof ({count}) to it." if count > 0 else ""
    proof_hi = f"\nआपके सबूत ({count}) भी साथ जोड़ दिए हैं।" if count > 0 else ""
    proof_mr = f"\nतुमचे पुरावे ({count}) सोबत जोडले आहेत." if count > 0 else ""
    prompts = {
        Language.EN: (
            "<b>Done, your complaint is registered.</b> Thank you for telling us.\n\n"
            f"Your complaint number is <code>{safe_id}</code>. Please keep it.{proof_en}\n\n"
            "An officer will look at it next. Send /status any time to see where it is, or "
            f"<code>/proof {safe_id}</code> to add another photo, video or recording."
        ),
        Language.HI: (
            "<b>हो गया, आपकी शिकायत दर्ज हो गई है।</b> बताने के लिए धन्यवाद।\n\n"
            f"आपका शिकायत नंबर <code>{safe_id}</code> है। इसे संभालकर रखें।{proof_hi}\n\n"
            "अब एक अधिकारी इसे देखेंगे। स्थिति जानने के लिए कभी भी /status भेजें, और फोटो, वीडियो या "
            f"रिकॉर्डिंग जोड़ने के लिए <code>/proof {safe_id}</code>।"
        ),
        Language.MR: (
            "<b>झालं, तुमची तक्रार नोंदवली आहे.</b> सांगितल्याबद्दल धन्यवाद.\n\n"
            f"तुमचा तक्रार क्रमांक <code>{safe_id}</code> आहे. तो जपून ठेवा.{proof_mr}\n\n"
            "आता एक अधिकारी ती पाहतील. स्थिती पाहण्यासाठी कधीही /status पाठवा, आणि फोटो, व्हिडिओ किंवा "
            f"रेकॉर्डिंग जोडण्यासाठी <code>/proof {safe_id}</code>."
        ),
    }
    return prompts[language]


def already_completed_message(language: Language, complaint_id: str) -> str:
    """Prevent duplicate creation feedback when Confirm is tapped repeatedly."""
    safe_id = html.escape(complaint_id)
    prompts = {
        Language.EN: (
            f"This one is already submitted. Its number is <code>{safe_id}</code>, and I did not "
            "make a second copy.\nIf there is another problem, just tell me."
        ),
        Language.HI: (
            f"यह शिकायत पहले ही दर्ज है। इसका नंबर <code>{safe_id}</code> है, दूसरी नहीं बनाई गई।\n"
            "कोई और समस्या हो तो बताइए।"
        ),
        Language.MR: (
            f"ही तक्रार आधीच नोंदवली आहे. तिचा क्रमांक <code>{safe_id}</code> आहे, दुसरी बनवली नाही.\n"
            "आणखी काही समस्या असेल तर सांगा."
        ),
    }
    return prompts[language]


def cancelled_message(language: Language) -> str:
    """Confirm active draft cancellation without creating a complaint."""
    prompts = {
        Language.EN: (
            "Okay, I have cancelled it. Nothing was sent.\n"
            "If you change your mind, just tell me the problem again."
        ),
        Language.HI: (
            "ठीक है, मैंने इसे रद्द कर दिया। कुछ भी नहीं भेजा गया।\nमन बदले तो समस्या फिर से बता दीजिए।"
        ),
        Language.MR: ("ठीक आहे, मी ते रद्द केलं. काहीही पाठवलेलं नाही.\nविचार बदलला तर समस्या पुन्हा सांगा."),
    }
    return prompts[language]


def no_active_draft_message(language: Language) -> str:
    """Inform user when /cancel is sent without an active draft."""
    prompts = {
        Language.EN: "There is nothing to cancel right now. If you have a problem, just tell me.",
        Language.HI: "अभी रद्द करने के लिए कुछ नहीं है। कोई समस्या हो तो बताइए।",
        Language.MR: "सध्या रद्द करण्यासारखं काही नाही. काही समस्या असेल तर सांगा.",
    }
    return prompts[language]


def help_message(language: Language) -> str:
    """Say how to use the bot, then list the commands."""
    prompts = {
        Language.EN: (
            "<b>Just tell me the problem.</b> Type it, or send a voice note, a photo or a video. "
            "I will ask if I need anything else.\n\n"
            "/start: begin again and choose a language\n"
            "/status: see where your complaints are\n"
            "/proof: add a photo, video or recording to a complaint\n"
            "/language: change the language\n"
            "/cancel: stop the complaint we are writing\n"
            "/help: show this again"
        ),
        Language.HI: (
            "<b>बस समस्या बता दीजिए।</b> लिखिए, या वॉइस संदेश, फोटो या वीडियो भेजिए। "
            "कुछ और चाहिए होगा तो मैं पूछ लूँगा।\n\n"
            "/start: फिर से शुरू करें और भाषा चुनें\n"
            "/status: आपकी शिकायतें कहाँ तक पहुँचीं\n"
            "/proof: शिकायत में फोटो, वीडियो या रिकॉर्डिंग जोड़ें\n"
            "/language: भाषा बदलें\n"
            "/cancel: जो शिकायत लिख रहे हैं उसे रोकें\n"
            "/help: यह फिर से देखें"
        ),
        Language.MR: (
            "<b>फक्त समस्या सांगा.</b> लिहा, किंवा व्हॉइस संदेश, फोटो किंवा व्हिडिओ पाठवा. "
            "आणखी काही हवं असेल तर मी विचारेन.\n\n"
            "/start: पुन्हा सुरू करा आणि भाषा निवडा\n"
            "/status: तुमच्या तक्रारी कुठपर्यंत आल्या\n"
            "/proof: तक्रारीला फोटो, व्हिडिओ किंवा रेकॉर्डिंग जोडा\n"
            "/language: भाषा बदला\n"
            "/cancel: सुरू असलेली तक्रार थांबवा\n"
            "/help: हे पुन्हा पहा"
        ),
    }
    return prompts[language]


def language_select_prompt(language: Language) -> str:
    """Localized prompt asking user to pick preferred language."""
    prompts = {
        Language.EN: "Which language would you like?",
        Language.HI: "आप कौन सी भाषा चाहेंगे?",
        Language.MR: "तुम्हाला कोणती भाषा हवी आहे?",
    }
    return prompts[language]


def language_updated_message(language: Language) -> str:
    """Confirm language preference change cleanly."""
    prompts = {
        Language.EN: "Okay, I will talk to you in English.",
        Language.HI: "ठीक है, अब हिन्दी में बात करेंगे।",
        Language.MR: "ठीक आहे, आता मराठीत बोलूया.",
    }
    return prompts[language]


def triage_welcome_prompt(language: Language) -> str:
    """Invite the citizen to tell the problem in their own words."""
    prompts = {
        Language.EN: (
            "What is the problem, and where is it? Tell me the way you would tell a neighbour, "
            "in English, Hindi or Marathi.\n\n"
            "You can type, or send a voice note, a photo or a video. "
            "I will read it back to you before anything is sent."
        ),
        Language.HI: (
            "क्या समस्या है और कहाँ है? जैसे किसी पड़ोसी को बताते हैं, वैसे ही बताइए, "
            "हिन्दी, मराठी या अंग्रेज़ी में।\n\n"
            "लिख सकते हैं, या वॉइस संदेश, फोटो या वीडियो भेज सकते हैं। "
            "भेजने से पहले मैं आपको पढ़कर दिखाऊँगा।"
        ),
        Language.MR: (
            "काय समस्या आहे आणि कुठे आहे? शेजाऱ्याला सांगता तसं सांगा, "
            "मराठी, हिंदी किंवा इंग्रजीत.\n\n"
            "लिहा, किंवा व्हॉइस संदेश, फोटो किंवा व्हिडिओ पाठवा. "
            "पाठवण्यापूर्वी मी तुम्हाला ते दाखवेन."
        ),
    }
    return prompts[language]


def triage_working_message(language: Language) -> str:
    """Reassure the citizen while their message is being read."""
    prompts = {
        Language.EN: "Got it, give me a moment to read this.",
        Language.HI: "मिल गया, एक पल दीजिए, पढ़ रहा हूँ।",
        Language.MR: "मिळालं, एक क्षण द्या, वाचतो आहे.",
    }
    return prompts[language]


def voice_unavailable_message() -> str:
    """Say plainly that voice notes cannot be read here; the language is not known yet."""
    return (
        "Sorry, I cannot listen to voice notes right now. Could you type it?\n"
        "माफ़ कीजिए, अभी मैं वॉइस संदेश नहीं सुन सकता। क्या आप लिखकर बता सकते हैं?\n"
        "माफ करा, सध्या मला व्हॉइस संदेश ऐकता येत नाही. लिहून सांगाल का?"
    )


def voice_not_understood_message() -> str:
    """Ask for a clearer or shorter recording, or text."""
    return (
        "Sorry, I could not hear that clearly. Could you record it again, a little slower, "
        "or type it?\n"
        "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। दोबारा थोड़ा धीरे रिकॉर्ड करें, या लिखकर बताएँ?\n"
        "माफ करा, नीट ऐकू आलं नाही. पुन्हा थोडं हळू रेकॉर्ड कराल का, किंवा लिहाल का?"
    )


def voice_heard_message(transcript: str) -> str:
    """Show the citizen exactly what speech recognition heard so they can correct it."""
    return f"🎤 <i>{html.escape(transcript)}</i>"


def ai_clarification_prompt(
    language: Language,
    question: str,
    *,
    understood: str | None = None,
    sensitive: bool = False,
) -> str:
    """Acknowledge what the citizen said, then ask one question."""
    safe_q = html.escape(question)
    if sensitive:
        opening = {
            Language.EN: "I am sorry this happened. You did the right thing by telling us.",
            Language.HI: "यह सुनकर दुख हुआ। आपने बताकर सही किया।",
            Language.MR: "हे ऐकून वाईट वाटलं. तुम्ही सांगितलंत ते बरं केलंत.",
        }[language]
    elif understood:
        safe_text = html.escape(understood.strip())
        opening = {
            Language.EN: f"Thank you, I have noted this: <i>{safe_text}</i>",
            Language.HI: f"धन्यवाद, मैंने यह लिख लिया है: <i>{safe_text}</i>",
            Language.MR: f"धन्यवाद, मी हे लिहून घेतलं आहे: <i>{safe_text}</i>",
        }[language]
    else:
        opening = {
            Language.EN: "Thank you, that helps.",
            Language.HI: "धन्यवाद, इससे मदद मिली।",
            Language.MR: "धन्यवाद, याची मदत झाली.",
        }[language]
    return f"{opening}\n\n{safe_q}"


def ai_fallback_manual_notice(language: Language) -> str:
    """Explain safe manual continuation when AI triage is unavailable or bypassed."""
    prompts = {
        Language.EN: (
            "I have saved what you told me. I could not work out the rest by myself, "
            "so let me ask you a few quick questions."
        ),
        Language.HI: ("आपकी बात मैंने सहेज ली है। बाकी मैं खुद नहीं समझ पाया, इसलिए कुछ छोटे सवाल पूछता हूँ।"),
        Language.MR: (
            "तुम्ही सांगितलेलं मी जतन केलं आहे. बाकीचं मला समजलं नाही, म्हणून काही छोटे प्रश्न विचारतो."
        ),
    }
    return prompts[language]


def fix_answer_message(
    lang: Language,
    answer: Literal["confirmed", "reopened", "why", "answered"],
    complaint_id: str,
) -> str:
    """Reply to a tap on the buttons under the message that a problem is solved."""
    texts = {
        "confirmed": {
            Language.EN: "Thank you for checking {id}. Your answer is saved.",
            Language.HI: "{id} की जाँच के लिए धन्यवाद। आपका उत्तर सहेज लिया गया है।",
            Language.MR: "{id} तपासल्याबद्दल धन्यवाद. तुमचे उत्तर नोंदवले आहे.",
        },
        "why": {
            Language.EN: "Sorry about that. What is wrong with {id}?",
            Language.HI: "क्षमा करें। {id} में क्या कमी है?",
            Language.MR: "क्षमस्व. {id} मध्ये काय चुकले आहे?",
        },
        "reopened": {
            Language.EN: "{id} is open again. The department gets your answer.",
            Language.HI: "{id} फिर से खोल दी गई है। आपका उत्तर विभाग को मिलेगा।",
            Language.MR: "{id} पुन्हा उघडली आहे. तुमचे उत्तर विभागाला मिळेल.",
        },
        "answered": {
            Language.EN: "There is nothing to answer for {id} now. Send /status to see it.",
            Language.HI: "{id} के लिए अभी कोई उत्तर नहीं चाहिए। देखने के लिए /status भेजें।",
            Language.MR: "{id} साठी आता उत्तराची गरज नाही. पाहण्यासाठी /status पाठवा.",
        },
    }
    return texts[answer][lang].format(id=complaint_id)


def idle_prompt(language: Language) -> str:
    """Invite the citizen to start when nothing is in progress."""
    prompts = {
        Language.EN: (
            "I am here. Tell me the problem and where it is, or send /start to go step by step.\n"
            "/status shows your earlier complaints, and /help shows what I can do."
        ),
        Language.HI: (
            "बताइए, क्या समस्या है और कहाँ है? या /start भेजें, एक-एक करके पूछूँगा।\n"
            "पुरानी शिकायतें: /status, मदद: /help"
        ),
        Language.MR: (
            "सांगा, काय समस्या आहे आणि कुठे आहे? किंवा /start पाठवा, एकेक करून विचारेन.\n"
            "जुन्या तक्रारी: /status, मदत: /help"
        ),
    }
    return prompts[language]


def not_a_complaint_message(language: Language) -> str:
    """Say that the message was not taken as a complaint, and what can be reported."""
    prompts = {
        Language.EN: (
            "That does not look like a complaint, so I have not written one.\n"
            "I take complaints about public problems, such as water, roads, garbage or street "
            "lights. Tell me the problem and where it is.\n"
            "/status shows your earlier complaints, and /help shows what I can do."
        ),
        Language.HI: (
            "यह शिकायत नहीं लगती, इसलिए मैंने कुछ दर्ज नहीं किया।\n"
            "मैं पानी, सड़क, कचरा या स्ट्रीट लाइट जैसी सार्वजनिक समस्याओं की शिकायत लेता हूँ। "
            "बताइए, क्या समस्या है और कहाँ है?\n"
            "पुरानी शिकायतें: /status, मदद: /help"
        ),
        Language.MR: (
            "ही तक्रार वाटत नाही, म्हणून मी काहीही नोंदवलेलं नाही.\n"
            "मी पाणी, रस्ते, कचरा किंवा पथदिवे अशा सार्वजनिक समस्यांच्या तक्रारी घेतो. "
            "सांगा, काय समस्या आहे आणि कुठे आहे?\n"
            "जुन्या तक्रारी: /status, मदत: /help"
        ),
    }
    return prompts[language]


def expired_session_prompt(language: Language) -> str:
    """Inform user that an inactive draft expired and was cleared."""
    prompts = {
        Language.EN: (
            "It has been a while, so I cleared the complaint we were writing. Nothing was sent.\n"
            "Send /start and we can begin again."
        ),
        Language.HI: (
            "काफी समय हो गया था, इसलिए अधूरी शिकायत हटा दी गई। कुछ भी नहीं भेजा गया।\n"
            "/start भेजें, फिर से शुरू करते हैं।"
        ),
        Language.MR: (
            "बराच वेळ झाला, म्हणून अर्धवट तक्रार काढून टाकली. काहीही पाठवलेलं नाही.\n"
            "/start पाठवा, पुन्हा सुरू करूया."
        ),
    }
    return prompts[language]


def invalid_step_input_prompt(language: Language) -> str:
    """Safely handle unexpected callbacks or out-of-order inputs."""
    prompts = {
        Language.EN: (
            "Sorry, that does not fit what I just asked. Please answer my last question, "
            "or send /cancel to stop."
        ),
        Language.HI: (
            "माफ़ कीजिए, यह मेरे पिछले सवाल का जवाब नहीं है। उसका जवाब दें, या रोकने के लिए /cancel भेजें।"
        ),
        Language.MR: (
            "माफ करा, हे माझ्या शेवटच्या प्रश्नाचं उत्तर नाही. त्याचं उत्तर द्या, "
            "किंवा थांबण्यासाठी /cancel पाठवा."
        ),
    }
    return prompts[language]


def tap_button_prompt(language: Language) -> str:
    """Ask for a tap when only the listed choices can be used."""
    prompts = {
        Language.EN: "For this one, please tap the closest button below.",
        Language.HI: "इसके लिए नीचे दिए बटनों में से सबसे करीब वाला दबाएँ।",
        Language.MR: "यासाठी खालील बटणांपैकी सर्वात जवळचं बटण दाबा.",
    }
    return prompts[language]


def status_empty_message(language: Language) -> str:
    """Respond when the requesting Telegram identity has no submitted complaints."""
    prompts = {
        Language.EN: (
            "You have not sent any complaints from this account yet.\n"
            "If something is wrong in your area, just tell me."
        ),
        Language.HI: (
            "इस खाते से अभी तक कोई शिकायत नहीं भेजी गई है।\nआपके इलाके में कोई समस्या हो तो बताइए।"
        ),
        Language.MR: (
            "या खात्यावरून अजून कोणतीही तक्रार पाठवलेली नाही.\nतुमच्या भागात काही समस्या असेल तर सांगा."
        ),
    }
    return prompts[language]


def status_denied_or_not_found_message(language: Language) -> str:
    """Return safe non-enumerable message for missing or unauthorized complaint lookup."""
    prompts = {
        Language.EN: "Complaint not found or you do not have permission to view it.",
        Language.HI: "शिकायत नहीं मिली या आपको इसे देखने की अनुमति नहीं है।",
        Language.MR: "तक्रार सापडली नाही किंवा तुम्हाला ती पाहण्याची परवानगी नाही.",
    }
    return prompts[language]


def invalid_complaint_id_message(language: Language) -> str:
    """Explain expected complaint ID format when /status <id> has bad syntax."""
    prompts = {
        Language.EN: (
            "That does not look like a complaint number. It should look like HF-2026-1A2B3C4D."
        ),
        Language.HI: "यह शिकायत नंबर नहीं लगता। नंबर ऐसा होता है: HF-2026-1A2B3C4D।",
        Language.MR: "हा तक्रार क्रमांक वाटत नाही. क्रमांक असा असतो: HF-2026-1A2B3C4D.",
    }
    return prompts[language]


def format_status_list(language: Language, complaints: Sequence[ComplaintRecord]) -> str:
    """Render scoped complaint status summary lines without leaking internal data."""
    headers = {
        Language.EN: "<b>Your submitted complaints:</b>",
        Language.HI: "<b>आपकी दर्ज की गई शिकायतें:</b>",
        Language.MR: "<b>तुमच्या नोंदवलेल्या तक्रारी:</b>",
    }
    lines = [headers[language], ""]
    for record in complaints[:10]:
        status_text = html.escape(STATUS_LABELS[language][record.status])
        urg_text = html.escape(URGENCY_LABELS[language][record.urgency])
        cat_text = html.escape(record.category_label)
        created_str = record.created_at.strftime("%Y-%m-%d %H:%M UTC")
        lines.append(
            f"• <code>{html.escape(record.complaint_id)}</code> — "
            f"{cat_text} | {urg_text} | {status_text} ({created_str})"
        )
    return "\n".join(lines)


def format_single_status(language: Language, record: ComplaintRecord) -> str:
    """Render single scoped complaint status safely."""
    status_text = html.escape(STATUS_LABELS[language][record.status])
    urg_text = html.escape(URGENCY_LABELS[language][record.urgency])
    cat_text = html.escape(record.category_label)
    created_str = record.created_at.strftime("%Y-%m-%d %H:%M UTC")
    return (
        f"<b>Complaint ID:</b> <code>{html.escape(record.complaint_id)}</code>\n"
        f"<b>Category:</b> {cat_text}\n"
        f"<b>Urgency:</b> {urg_text}\n"
        f"<b>Status:</b> {status_text}\n"
        f"<b>Submitted:</b> {created_str}"
    )


def safe_internal_error_message(language: Language) -> str:
    """Generic safe fallback when an unexpected backend error occurs."""
    prompts = {
        Language.EN: "Sorry, something went wrong on my side. Please send that again.",
        Language.HI: "माफ़ कीजिए, मेरी तरफ से कुछ गड़बड़ हुई। कृपया दोबारा भेजें।",
        Language.MR: "माफ करा, माझ्याकडून काहीतरी चुकलं. कृपया पुन्हा पाठवा.",
    }
    return prompts[language]


def _media_name(language: Language, media_kind: str) -> str:
    names = {
        Language.EN: {"photo": "photo", "video": "video", "audio": "recording"},
        Language.HI: {"photo": "फोटो", "video": "वीडियो", "audio": "रिकॉर्डिंग"},
        Language.MR: {"photo": "फोटो", "video": "व्हिडिओ", "audio": "रेकॉर्डिंग"},
    }[language]
    return names.get(media_kind.lower(), html.escape(media_kind))


def proof_attached_to_draft_message(
    language: Language,
    *,
    media_kind: str,
    summary: str,
    count: int,
    max_count: int,
    needs_description: bool = False,
    follow_up: str | None = None,
) -> str:
    """Thank the citizen for a photo, video or recording added to the draft."""
    kind = _media_name(language, media_kind)
    safe_sum = html.escape(summary)
    if follow_up is not None:
        follow = html.escape(follow_up)
    elif needs_description:
        follow = {
            Language.EN: "Now tell me what the problem is and where it is. Type or speak.",
            Language.HI: "अब बताइए समस्या क्या है और कहाँ है। लिखिए या बोलिए।",
            Language.MR: "आता सांगा, समस्या काय आहे आणि कुठे आहे. लिहा किंवा बोला.",
        }[language]
    else:
        follow = {
            Language.EN: "You can send more, or tap Yes, send it when you are ready.",
            Language.HI: "और भेज सकते हैं, या तैयार हों तो हाँ, भेज दें दबाएँ।",
            Language.MR: "आणखी पाठवू शकता, किंवा तयार असाल तर हो, पाठवा दाबा.",
        }[language]
    prompts = {
        Language.EN: (
            f"<b>Thank you, I have your {kind}</b> ({count} of {max_count}).\n"
            f"What I found: {safe_sum}\n\n{follow}"
        ),
        Language.HI: (
            f"<b>धन्यवाद, आपका {kind} मिल गया</b> ({count}/{max_count})।\n"
            f"मुझे यह मिला: {safe_sum}\n\n{follow}"
        ),
        Language.MR: (
            f"<b>धन्यवाद, तुमचा {kind} मिळाला</b> ({count}/{max_count}).\n"
            f"मला हे आढळलं: {safe_sum}\n\n{follow}"
        ),
    }
    return prompts[language].rstrip()


def proof_attached_to_complaint_message(
    language: Language,
    *,
    complaint_id: str,
    media_kind: str,
    summary: str,
    transcript: str | None = None,
) -> str:
    """Confirm a photo, video, or audio proof was attached to an existing complaint."""
    safe_id = html.escape(complaint_id)
    kind = _media_name(language, media_kind)
    safe_sum = html.escape(summary)
    heard = html.escape(transcript[:280]) if transcript else ""
    prompts = {
        Language.EN: (
            f"<b>Thank you, I added your {kind} to complaint <code>{safe_id}</code>.</b>\n"
            f"What I found: {safe_sum}"
            + (f"\nWhat I heard: {heard}" if heard else "")
            + "\n\nThe officer can see it now."
        ),
        Language.HI: (
            f"<b>धन्यवाद, आपका {kind} शिकायत <code>{safe_id}</code> में जोड़ दिया है।</b>\n"
            f"मुझे यह मिला: {safe_sum}"
            + (f"\nमैंने यह सुना: {heard}" if heard else "")
            + "\n\nअधिकारी अब इसे देख सकते हैं।"
        ),
        Language.MR: (
            f"<b>धन्यवाद, तुमचा {kind} तक्रार <code>{safe_id}</code> मध्ये जोडला आहे.</b>\n"
            f"मला हे आढळलं: {safe_sum}"
            + (f"\nमी हे ऐकलं: {heard}" if heard else "")
            + "\n\nअधिकारी आता तो पाहू शकतात."
        ),
    }
    return prompts[language]


def proof_question_message(language: Language, *, sensitive: bool = False) -> str:
    """Ask for proof once the complaint is ready, without making it a condition."""
    if sensitive:
        return {
            Language.EN: (
                "If you already have something that shows what happened, you can send it here. "
                "Please do not take any risk to get it.\n\n"
                "If anyone is in danger right now, call <b>112</b>."
            ),
            Language.HI: (
                "अगर आपके पास पहले से कुछ है जो यह दिखाता हो, तो यहाँ भेज सकते हैं। "
                "इसके लिए कोई जोखिम न लें।\n\n"
                "अगर अभी कोई खतरे में है, तो <b>112</b> पर कॉल करें।"
            ),
            Language.MR: (
                "हे दाखवणारं काही तुमच्याकडे आधीच असेल तर इथे पाठवू शकता. "
                "त्यासाठी कोणताही धोका पत्करू नका.\n\n"
                "आत्ता कुणी धोक्यात असेल तर <b>112</b> वर कॉल करा."
            ),
        }[language]
    prompts = {
        Language.EN: (
            "📷 <b>Do you have a photo or a video of it?</b>\n"
            "Send it here. It helps the officer understand the problem faster.\n\n"
            "If not, that is fine. Just tap <b>Yes, send it</b> above."
        ),
        Language.HI: (
            "📷 <b>क्या आपके पास इसका कोई फोटो या वीडियो है?</b>\n"
            "यहीं भेज दीजिए। इससे अधिकारी समस्या जल्दी समझ पाएँगे।\n\n"
            "नहीं है तो कोई बात नहीं, ऊपर <b>हाँ, भेज दें</b> दबाएँ।"
        ),
        Language.MR: (
            "📷 <b>तुमच्याकडे याचा फोटो किंवा व्हिडिओ आहे का?</b>\n"
            "इथेच पाठवा. त्यामुळे अधिकाऱ्यांना समस्या लवकर समजेल.\n\n"
            "नसेल तरी चालेल, वर <b>हो, पाठवा</b> दाबा."
        ),
    }
    return prompts[language]


def proof_ready_prompt(language: Language, complaint_id: str | None = None) -> str:
    """Prompt citizen to upload photo, video, or audio proof."""
    if complaint_id:
        safe_id = html.escape(complaint_id)
        prompts = {
            Language.EN: (
                f"Sure. Send me the photo, video or recording for <code>{safe_id}</code> now "
                "(up to 15 MB)."
            ),
            Language.HI: (
                f"ज़रूर। <code>{safe_id}</code> के लिए फोटो, वीडियो या रिकॉर्डिंग अभी भेजें (15 MB तक)।"
            ),
            Language.MR: (
                f"नक्की. <code>{safe_id}</code> साठी फोटो, व्हिडिओ किंवा रेकॉर्डिंग आता पाठवा "
                "(15 MB पर्यंत)."
            ),
        }
        return prompts[language]
    prompts = {
        Language.EN: (
            "Which complaint is it for? Send its number like this:\n"
            "<code>/proof HF-2026-XXXXXXXX</code>\n"
            "For a new problem, just send me the photo, video or recording."
        ),
        Language.HI: (
            "यह किस शिकायत के लिए है? उसका नंबर ऐसे भेजें:\n"
            "<code>/proof HF-2026-XXXXXXXX</code>\n"
            "नई समस्या हो तो सीधे फोटो, वीडियो या रिकॉर्डिंग भेज दीजिए।"
        ),
        Language.MR: (
            "हे कोणत्या तक्रारीसाठी आहे? तिचा क्रमांक असा पाठवा:\n"
            "<code>/proof HF-2026-XXXXXXXX</code>\n"
            "नवीन समस्या असेल तर थेट फोटो, व्हिडिओ किंवा रेकॉर्डिंग पाठवा."
        ),
    }
    return prompts[language]


def proof_upload_error_message(language: Language, detail: str) -> str:
    """Return safe user-facing feedback when media validation or download fails."""
    safe_detail = html.escape(detail)
    prompts = {
        Language.EN: f"Sorry, I could not add that file. {safe_detail}",
        Language.HI: f"माफ़ कीजिए, यह फ़ाइल नहीं जुड़ पाई। {safe_detail}",
        Language.MR: f"माफ करा, ही फाइल जोडता आली नाही. {safe_detail}",
    }
    return prompts[language]
