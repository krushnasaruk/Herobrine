"""Other spellings citizens use for the stored places of Nanded district.

They live in the code, so Hindi and Marathi names are found in every database, seeded or not.
Spellings that are also ordinary words are left out, such as "लहान" (small) for Lahan and
"सिंधी" (a language) for Sindhi.
"""

from __future__ import annotations

_TALUKAS: dict[str, tuple[str, ...]] = {
    "Ardhapur": ("अर्धापूर", "अर्धापुर"),
    "Bhokar": ("भोकर",),
    "Biloli": ("बिलोली",),
    "Degloor": ("देगलूर", "Deglur"),
    "Dharmabad": ("धर्माबाद",),
    "Hadgaon": ("हदगाव", "हदगांव"),
    "Himayatnagar": ("हिमायतनगर", "हिमायत नगर"),
    "Kandhar": ("कंधार",),
    "Kinwat": ("किनवट",),
    # "लोह्या" is the form before an ending, as in "लोह्यात" (in Loha).
    "Loha": ("लोहा", "लोह्या"),
    "Mahur": ("माहूर", "माहुर"),
    "Mudkhed": ("मुदखेड",),
    "Mukhed": ("मुखेड",),
    "Naigaon": ("नायगाव", "नायगांव"),
    "Nanded": ("नांदेड", "नांदेड़"),
    "Umri": ("उमरी",),
}

PLACE_SPELLINGS: dict[str, tuple[str, ...]] = {
    **_TALUKAS,
    **{
        f"{name} Town": tuple(f"{spelling} शहर" for spelling in spellings)
        for name, spellings in _TALUKAS.items()
    },
    "Anjankhed": ("अंजनखेड",),
    "Babulgaon": ("बाबुळगाव", "बाबुलगाव", "बाबुलगांव"),
    "Bahadarpura": ("बहादरपुरा", "बहादुरपुरा"),
    "Barad": ("बारड",),
    "CIDCO": ("सिडको",),
    "Dhanora": ("धानोरा",),
    "Gunj": ("गुंज",),
    "Hanegaon": ("हाणेगाव", "हानेगाव", "हानेगांव"),
    "Islapur": ("इस्लापूर",),
    "Itwara": ("इतवारा",),
    "Jamb": ("जांब",),
    "Karkheli": ("करखेली",),
    "Kinhi": ("किन्ही",),
    "Kuntur": ("कुंटूर",),
    "Malegaon": ("मालेगाव", "मालेगांव"),
    "Malgund": ("मालगुंड",),
    "Mughat": ("मुगट",),
    "Narsi": ("नरसी",),
    "Pangri": ("पांगरी",),
    "Pathrad": ("पाथरड",),
    "Pimparkhed": ("पिंपरखेड",),
    "Pota": ("पोटा",),
    "Ravi": ("रावी",),
    "Rui": ("रुई",),
    "Shirur": ("शिरूर",),
    "Shivaji Nagar": ("शिवाजी नगर", "शिवाजीनगर", "Shivajinagar"),
    "Sonkhed": ("सोनखेड",),
    "Takli": ("टाकळी", "टाकली"),
    "Tamsa": ("तामसा",),
    "Taroda": ("तरोडा",),
    "Thara": ("थारा",),
    "Wai": ("वाई",),
    "Wazirabad": ("Vazirabad", "वजिराबाद", "वझिराबाद"),
}
