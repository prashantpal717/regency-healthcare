"""Button-driven appointment booking on WhatsApp (Aria-on-WhatsApp Phase 7).

A zero-typing, tap-only booking flow layered on top of the existing in-chat
booking facade (``aria_service.search_doctors_for_aria`` →
``list_available_dates_for_aria`` → ``list_slots_for_aria`` → ``book_via_aria``)
that already powers the web/voice channels. WhatsApp only adds the transport:
Meta Interactive List / Reply-Button messages for each pick, plus a Redis-backed
session that remembers where the patient is in the flow.

Flow (each arrow is one tap)::

    [who is it for?] → [specialty] → [city] → [doctor] → [date] → [slot] → [Confirm ✅] → booked

Entry points (both button-based):
  * Tapping a doctor in any Aria doctor-search list (row id ``bk:doc:<id>``)
    jumps straight to the date step — specialty/city/doctor already known.
  * A "book appointment" message with no doctor starts at the specialty step.

Identity gate (runs first, at either entry point):
  * **Multiple patients** registered under this number → a "who is this
    appointment for?" picker; the flow then books strictly for the selected
    patient (``patient_id``, ownership re-validated server-side at booking
    time). One patient → selected silently.
  * **No patient at all** (first-time WhatsApp user) → a short onboarding
    detour mirroring the web Aria flow: ask their name, capture the mobile
    number automatically from the ``wa_id`` (never typed), ask + confirm
    DOB/age, and take an explicit DPDP consent tap before the details are
    registered. Only then does the booking continue.
  * Reschedule/cancel skip the gate — they act on an existing appointment,
    whose patient is fixed.

Addressing rule (owner requirement): only these booking steps reference the
*selected* patient's name; general conversation (the Aria adapter, greeting)
always addresses the main account holder
(``whatsapp_identity_service.main_account_holder``).

Manage flows (Phase 8 — parity with the web chat's ManageBookingFlow)::

    "cancel my appointment"     → [pick appointment] → [Yes, cancel ✅ / Keep] → cancelled
    "reschedule my appointment" → [pick appointment] → [session | date → slot] → [Confirm ✅] → rebooked

Mirrors the web widget's lookup → list → cancel/reschedule steps, except the
identity anchor is free: the ``wa_id`` *is* the phone number the web flow has
to ask for, so the lookup (``aria_service.find_appointments_for_management``)
and the actions themselves (``aria_service.cancel_via_aria`` /
``reschedule_via_aria``) are the exact same service calls the
``/api/aria/booking/*`` endpoints delegate to. Reschedule keeps the web
widget's mode rule — an OPD booking moves onto a new OPD session, a
Teleconsult onto a new slot, never a switch — and reuses this module's
existing session/date/slot pickers, with the Confirm tap routed to
``reschedule_via_aria`` instead of a fresh booking. The acted-on appointment
id must be one of the ids this flow itself listed for the contact (stored in
the session), so a hand-crafted ``bk:cxl:<uuid>`` / ``bk:rs:<uuid>`` reply can
never touch a stranger's appointment.

Ownership: this service claims every inbound whose interactive reply id is
namespaced ``bk:`` and every inbound arriving while a booking session is live,
so the webhook router hands it the message *before* Aria's free-text adapter.
Consent + the actual DB write are delegated to ``book_via_aria`` (DPDP gate +
guest-patient find/create + transactional ``appointment_service.book_appointment``);
the explicit **Confirm** tap is the human-in-the-loop authorisation moment.

Transport-only beyond that: never raises to the router (its per-message
try/except is the backstop), and every interactive send needs Meta's 24h
window — always open here since each step is a direct reply to a tap.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.specialty import Specialty
from app.schemas.aria import AriaBookingRequest, AriaRescheduleRequest
from app.schemas.whatsapp import WhatsAppInboundMessage
from app.services import (
    aria_service,
    opd_booking_service,
    whatsapp_identity_service,
    whatsapp_lang_service,
    whatsapp_service,
)

log = structlog.get_logger()


# ── Session storage (Redis) ────────────────────────────────────────────────

_BOOKING_KEY_PREFIX = "whatsapp_booking"
# Reuse the identity-disambiguation TTL — same "a stateful WhatsApp prompt
# that should not linger forever" lifetime (≈1h).
_SESSION_TTL_SECONDS = settings.WHATSAPP_DISAMBIG_PROMPT_TTL_SECONDS

# Every interactive id this flow owns is namespaced so the router can route a
# tap to booking without guessing. ``bk:<kind>:<value>``.
_ID_PREFIX = "bk:"

# Flow steps (stored in the session's ``step`` field).
STEP_MEMBER = "choosing_patient"               # multi-patient number: whom for?
STEP_REG_NAME = "onboarding_name"              # first-time user: name (typed)
STEP_REG_DOB = "onboarding_dob"                # first-time user: DOB or age (typed)
STEP_REG_CONFIRM = "onboarding_confirm"        # first-time user: details + consent tap
STEP_SPECIALTY = "choosing_specialty"
STEP_CITY = "choosing_city"
STEP_DOCTOR = "choosing_doctor"
STEP_TYPE = "choosing_type"
STEP_OPD_SESSION = "choosing_opd_session"  # OPD = token queue (first-come)
STEP_DATE = "choosing_date"
STEP_SLOT = "choosing_slot"
STEP_CONFIRM = "confirming"
STEP_CANCEL_PICK = "cancel_choosing_appt"      # cancellation: pick which booking
STEP_CANCEL_CONFIRM = "cancel_confirming"      # cancellation: Yes/Keep gate
STEP_RESCH_PICK = "resch_choosing_appt"        # reschedule: pick which booking

_CITIES = ["Kanpur", "Lucknow", "Gorakhpur", "Kannauj"]
_DEFAULT_COMPLAINT = "Consultation via WhatsApp"
_MAX_STRAYS = 2  # after this many non-tap replies, hand back to Aria


# ── Bilingual copy (mirror prompts.py: one dict per language) ───────────────

# Message design system (mirrors Meta's business-messaging guidance):
#   * one skeleton everywhere — "<emoji> *Title*" → one fact per line with a
#     stable emoji anchor → blank line → next step / support footer;
#   * a fixed emoji vocabulary (📅 date · 🕐 time · 👨‍⚕️ doctor · 🏥 hospital ·
#     🎟️ token · 💰 fee · 🆔 ref · ✅ success · ❌ stopped · 🔁 reschedule ·
#     ⏳ wait/timeout · ⚠️ soft failure · 📞 support) — one anchor per fact,
#     never decorative runs of emojis;
#   * repeatable fragments (`support_footer`, `manage_hint`, `book_hint`) are
#     single keys so every flow closes with *identical* wording — consistency
#     across turns is what makes the bot feel dependable.
# WhatsApp renders *single-asterisk* bold; keep titles short for phone widths.
_COPY: dict[str, dict[str, str]] = {
    "en": {
        # Shared repeatable fragments — reuse these, never re-type them.
        "support_footer": "📞 Need help? Call *92 2805 2805*",
        "manage_hint": "✍️ Message *reschedule* or *cancel appointment* anytime to make changes.",
        "book_hint": "✍️ Message *book appointment* anytime to start again.",
        # Identity gate: whom is this appointment for?
        "member_prompt": (
            "🙋 *Who is this appointment for?*\n\n"
            "Multiple patients are registered under this number.\n"
            "Which person do you want me to proceed with the appointment for?"
        ),
        "member_button": "Choose patient",
        "member_section": "Patients on this number",
        "member_main_tag": "Account holder",
        "member_expired": (
            "⏳ *That selection didn't go through.*\n\n"
            "✍️ Message *book appointment* to start again."
        ),
        # First-time-user onboarding (registration before the first booking)
        "reg_name_prompt": (
            "👋 *Welcome to Regency Healthcare!*\n\n"
            "It looks like this is your first booking with us, so let me "
            "quickly register you.\n\n"
            "📱 Your mobile number is picked up automatically from this "
            "WhatsApp account — no need to type it.\n\n"
            "✍️ First, what's your *full name*?"
        ),
        "reg_name_invalid": "🤔 Please send just your name — for example, *Rahul Sharma*.",
        "reg_dob_prompt": (
            "📅 Thanks, *{name}*!\n\n"
            "Now please share your *date of birth* (like *12/08/1990*) "
            "or your *current age* in years (like *35*)."
        ),
        "reg_dob_invalid": (
            "🤔 I couldn't read that.\n\n"
            "Please send your date of birth like *12/08/1990*, "
            "or just your age like *35*."
        ),
        "reg_confirm_prompt": (
            "📋 *Please confirm your details*\n\n"
            "👤 Name: *{name}*\n"
            "📱 Mobile: *{phone}* (from this WhatsApp)\n"
            "🎂 {dob_label}\n\n"
            "🔒 By tapping *I agree* you consent to Regency Healthcare "
            "storing these details to register you and manage your "
            "appointments (DPDP Act 2023 — used only for this purpose)."
        ),
        "reg_agree_btn": "I agree ✅",
        "reg_edit_btn": "Edit details",
        "reg_done": "✅ *You're registered, {name}!*\n\nLet's continue with your booking…",
        "reg_failed": (
            "⚠️ *Couldn't complete your registration* just now.\n\n"
            "📞 Need help? Call *92 2805 2805*"
        ),
        # Booking steps
        "specialty_prompt": "🩺 *Let's book your appointment!*\n\nWhich department do you need?",
        "specialty_button": "Choose department",
        "specialty_section": "Departments",
        "city_prompt": "🏥 *Choose your city*\n\nWhich city would you like to visit?",
        "city_button": "Choose city",
        "city_section": "Regency cities",
        "doctor_prompt": "👨‍⚕️ *Available doctors*\n\nTap one to continue:",
        "doctor_button": "Choose doctor",
        "doctor_section": "Doctors",
        "type_prompt": (
            "🩺 *How would you like to consult?*\n\n"
            "• *Hospital (OPD)* — visit in person, token queue\n"
            "• *Video consult* — fixed time, from home"
        ),
        "type_opd_btn": "Hospital (OPD)",
        "type_tele_btn": "Video consult",
        "type_opd_label": "OPD — hospital visit",
        "type_tele_label": "Tele-consultation (video)",
        "opd_session_prompt": (
            "🎟️ *OPD runs on a token queue* (first-come, first-served).\n\n"
            "Pick a session that suits you:"
        ),
        "opd_session_button": "Choose session",
        "opd_session_section": "OPD sessions",
        "no_opd_sessions": (
            "⚠️ *No open OPD sessions* for that doctor in the next 2 weeks.\n\n"
            "You could try a *video consult* instead.\n\n"
            "📞 Need help? Call *92 2805 2805*"
        ),
        "date_prompt": "📅 *Great choice!*\n\nWhich day works for you?",
        "date_button": "Choose date",
        "date_section": "Available days",
        "slot_prompt": "🕐 *Pick a time slot:*",
        "slot_button": "Choose time",
        "slot_section": "Available times",
        "confirm_btn": "Confirm ✅",
        "cancel_btn": "Cancel",
        "cancelled": (
            "❌ *Booking stopped*\n\n"
            "No problem — nothing was booked. 😊\n\n"
            "✍️ Message *book appointment* anytime to start again."
        ),
        "no_doctors": (
            "⚠️ *No doctors found* for that just now.\n\n"
            "Please try another department or city.\n\n"
            "📞 Need help? Call *92 2805 2805*"
        ),
        "no_dates": (
            "⚠️ *No open days* for that doctor in the next two weeks.\n\n"
            "Please pick another doctor.\n\n"
            "📞 Need help? Call *92 2805 2805*"
        ),
        "no_slots": "⚠️ *No free times left* on that day.\n\nPlease pick another day.",
        "stray": "👆 Please tap one of the options above to continue, or tap *Cancel* to stop.",
        "expired": (
            "⏳ *Your booking session timed out.*\n\n"
            "✍️ Message *book appointment* anytime to start again."
        ),
        # Manage flows (cancel / reschedule)
        "cancel_pick_prompt": "🗂️ *Your upcoming appointments*\n\nWhich one would you like to cancel?",
        "cancel_pick_button": "Choose appointment",
        "cancel_pick_section": "Your appointments",
        "no_active_appts": (
            "🔍 *No upcoming appointments* found on this number.\n\n"
            "If you booked with a different number, we can help on the phone.\n\n"
            "📞 Need help? Call *92 2805 2805*"
        ),
        "cancel_yes_btn": "Yes, cancel it",
        "cancel_keep_btn": "Keep it",
        "cancel_kept": (
            "👍 *No changes made*\n\n"
            "Your appointment is still on — see you there! 😊"
        ),
        "cancel_expired": (
            "⏳ *That cancellation request timed out.*\n\n"
            "✍️ Message *cancel appointment* to start again."
        ),
        "resch_pick_prompt": "🔁 *Your upcoming appointments*\n\nWhich one would you like to reschedule?",
        "resch_confirm_prompt": "🔁 *Confirm your appointment's new time*",
        "resch_expired": (
            "⏳ *That reschedule request timed out.*\n\n"
            "✍️ Message *reschedule appointment* to start again."
        ),
        # "My appointments" list
        "list_title": "📋 *Your upcoming appointments* ({count})",
        "list_more": "…and {count} more",
        # Scope guardrail — the request named another hospital.
        "off_scope_facility": (
            "🙏 *I can only help with Regency Healthcare*\n"
            "(Kanpur · Lucknow · Gorakhpur)\n\n"
            "I can't book or manage appointments at other hospitals — "
            "but I'd be happy to help you see a Regency doctor.\n\n"
            "✍️ Message *book appointment* to see our doctors.\n"
            "📞 Need help? Call *92 2805 2805*"
        ),
    },
    "hi": {
        # Shared repeatable fragments — reuse these, never re-type them.
        "support_footer": "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें",
        "manage_hint": "✍️ बदलाव के लिए कभी भी *reschedule* या *cancel appointment* लिखें।",
        "book_hint": "✍️ दोबारा शुरू करने के लिए कभी भी *book appointment* लिखें।",
        # Identity gate: whom is this appointment for?
        "member_prompt": (
            "🙋 *यह अपॉइंटमेंट किसके लिए है?*\n\n"
            "इस नंबर पर एक से अधिक मरीज़ दर्ज हैं।\n"
            "मैं किस व्यक्ति के लिए अपॉइंटमेंट आगे बढ़ाऊँ?"
        ),
        "member_button": "मरीज़ चुनें",
        "member_section": "इस नंबर के मरीज़",
        "member_main_tag": "खाताधारक",
        "member_expired": (
            "⏳ *वह चुनाव पूरा नहीं हो सका।*\n\n"
            "✍️ दोबारा शुरू करने के लिए *book appointment* लिखें।"
        ),
        # First-time-user onboarding (registration before the first booking)
        "reg_name_prompt": (
            "👋 *Regency Healthcare में आपका स्वागत है!*\n\n"
            "लगता है यह हमारे साथ आपकी पहली बुकिंग है, तो पहले मैं आपका "
            "पंजीकरण कर लेती हूँ।\n\n"
            "📱 आपका मोबाइल नंबर इसी WhatsApp खाते से अपने-आप ले लिया गया है "
            "— टाइप करने की ज़रूरत नहीं।\n\n"
            "✍️ सबसे पहले, आपका *पूरा नाम* क्या है?"
        ),
        "reg_name_invalid": "🤔 कृपया केवल अपना नाम भेजें — जैसे, *राहुल शर्मा*।",
        "reg_dob_prompt": (
            "📅 धन्यवाद, *{name}*!\n\n"
            "अब कृपया अपनी *जन्म तिथि* भेजें (जैसे *12/08/1990*) "
            "या अपनी *वर्तमान आयु* वर्षों में (जैसे *35*)।"
        ),
        "reg_dob_invalid": (
            "🤔 यह समझ नहीं आया।\n\n"
            "कृपया जन्म तिथि *12/08/1990* जैसे भेजें, "
            "या केवल आयु जैसे *35*।"
        ),
        "reg_confirm_prompt": (
            "📋 *कृपया अपनी जानकारी की पुष्टि करें*\n\n"
            "👤 नाम: *{name}*\n"
            "📱 मोबाइल: *{phone}* (इसी WhatsApp से)\n"
            "🎂 {dob_label}\n\n"
            "🔒 *सहमत हूँ* दबाने पर आप Regency Healthcare को पंजीकरण और "
            "अपॉइंटमेंट प्रबंधन हेतु यह जानकारी सुरक्षित रखने की सहमति देते "
            "हैं (DPDP Act 2023 — केवल इसी उद्देश्य के लिए)।"
        ),
        "reg_agree_btn": "सहमत हूँ ✅",
        "reg_edit_btn": "जानकारी बदलें",
        "reg_done": "✅ *आपका पंजीकरण हो गया, {name}!*\n\nचलिए आपकी बुकिंग आगे बढ़ाते हैं…",
        "reg_failed": (
            "⚠️ *अभी आपका पंजीकरण पूरा नहीं हो सका।*\n\n"
            "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें"
        ),
        # Booking steps
        "specialty_prompt": "🩺 *चलिए आपका अपॉइंटमेंट बुक करते हैं!*\n\nआपको कौन-सा विभाग चाहिए?",
        "specialty_button": "विभाग चुनें",
        "specialty_section": "विभाग",
        "city_prompt": "🏥 *अपना शहर चुनें*\n\nआप किस शहर में दिखाना चाहेंगे?",
        "city_button": "शहर चुनें",
        "city_section": "Regency शहर",
        "doctor_prompt": "👨‍⚕️ *उपलब्ध डॉक्टर*\n\nआगे बढ़ने के लिए किसी एक को चुनें:",
        "doctor_button": "डॉक्टर चुनें",
        "doctor_section": "डॉक्टर",
        "type_prompt": (
            "🩺 *आप कैसे परामर्श करना चाहेंगे?*\n\n"
            "• *अस्पताल (OPD)* — अस्पताल आकर, टोकन कतार\n"
            "• *वीडियो परामर्श* — तय समय पर, घर से"
        ),
        "type_opd_btn": "अस्पताल (OPD)",
        "type_tele_btn": "वीडियो परामर्श",
        "type_opd_label": "OPD — अस्पताल में",
        "type_tele_label": "टेली-परामर्श (वीडियो)",
        "opd_session_prompt": (
            "🎟️ *OPD टोकन कतार पर चलता है* (पहले आओ, पहले पाओ)।\n\n"
            "अपने लिए एक सत्र चुनें:"
        ),
        "opd_session_button": "सत्र चुनें",
        "opd_session_section": "OPD सत्र",
        "no_opd_sessions": (
            "⚠️ *अगले 2 हफ़्तों में* उस डॉक्टर का कोई खुला OPD सत्र नहीं है।\n\n"
            "आप *वीडियो परामर्श* आज़मा सकते हैं।\n\n"
            "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें"
        ),
        "date_prompt": "📅 *बढ़िया चुनाव!*\n\nआपके लिए कौन-सा दिन ठीक रहेगा?",
        "date_button": "दिन चुनें",
        "date_section": "उपलब्ध दिन",
        "slot_prompt": "🕐 *एक समय चुनें:*",
        "slot_button": "समय चुनें",
        "slot_section": "उपलब्ध समय",
        "confirm_btn": "पुष्टि करें ✅",
        "cancel_btn": "रद्द करें",
        "cancelled": (
            "❌ *बुकिंग रोक दी गई*\n\n"
            "कोई बात नहीं — कुछ भी बुक नहीं हुआ। 😊\n\n"
            "✍️ दोबारा शुरू करने के लिए कभी भी *book appointment* लिखें।"
        ),
        "no_doctors": (
            "⚠️ *अभी कोई डॉक्टर नहीं मिला।*\n\n"
            "कृपया दूसरा विभाग या शहर आज़माएँ।\n\n"
            "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें"
        ),
        "no_dates": (
            "⚠️ *अगले दो हफ़्तों में* उस डॉक्टर का कोई खाली दिन नहीं है।\n\n"
            "कृपया दूसरा डॉक्टर चुनें।\n\n"
            "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें"
        ),
        "no_slots": "⚠️ *उस दिन कोई खाली समय नहीं बचा।*\n\nकृपया दूसरा दिन चुनें।",
        "stray": "👆 जारी रखने के लिए कृपया ऊपर दिए विकल्पों में से एक चुनें, या रोकने के लिए *Cancel* दबाएँ।",
        "expired": (
            "⏳ *आपका बुकिंग सत्र समाप्त हो गया।*\n\n"
            "✍️ दोबारा शुरू करने के लिए कभी भी *book appointment* लिखें।"
        ),
        # Manage flows (cancel / reschedule)
        "cancel_pick_prompt": "🗂️ *आपकी आगामी अपॉइंटमेंट*\n\nआप कौन-सी रद्द करना चाहेंगे?",
        "cancel_pick_button": "अपॉइंटमेंट चुनें",
        "cancel_pick_section": "आपकी अपॉइंटमेंट",
        "no_active_appts": (
            "🔍 *इस नंबर पर कोई आगामी अपॉइंटमेंट नहीं मिली।*\n\n"
            "अगर आपने किसी और नंबर से बुक किया है, तो हम फ़ोन पर मदद कर सकते हैं।\n\n"
            "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें"
        ),
        "cancel_yes_btn": "हाँ, रद्द करें",
        "cancel_keep_btn": "रहने दें",
        "cancel_kept": (
            "👍 *कोई बदलाव नहीं किया गया*\n\n"
            "आपकी अपॉइंटमेंट यथावत है — मिलते हैं! 😊"
        ),
        "cancel_expired": (
            "⏳ *वह रद्द करने का अनुरोध समाप्त हो गया।*\n\n"
            "✍️ दोबारा शुरू करने के लिए *cancel appointment* लिखें।"
        ),
        "resch_pick_prompt": "🔁 *आपकी आगामी अपॉइंटमेंट*\n\nआप कौन-सी बदलना चाहेंगे?",
        "resch_confirm_prompt": "🔁 *अपनी अपॉइंटमेंट के नए समय की पुष्टि करें*",
        "resch_expired": (
            "⏳ *वह पुनर्निर्धारण अनुरोध समाप्त हो गया।*\n\n"
            "✍️ दोबारा शुरू करने के लिए *reschedule appointment* लिखें।"
        ),
        # "My appointments" list
        "list_title": "📋 *आपकी आगामी अपॉइंटमेंट* ({count})",
        "list_more": "…और {count} अन्य",
        # Scope guardrail — the request named another hospital.
        "off_scope_facility": (
            "🙏 *मैं केवल Regency Healthcare के लिए मदद कर सकती हूँ*\n"
            "(कानपुर · लखनऊ · गोरखपुर)\n\n"
            "मैं दूसरे अस्पतालों की अपॉइंटमेंट बुक या मैनेज नहीं कर सकती — "
            "लेकिन Regency के डॉक्टर से मिलवाने में ख़ुशी होगी।\n\n"
            "✍️ हमारे डॉक्टर देखने के लिए *book appointment* लिखें।\n"
            "📞 मदद चाहिए? *92 2805 2805* पर कॉल करें"
        ),
    },
}


def _t(lang: str, key: str) -> str:
    """Copy lookup with English fallback (mirrors ``prompts.template``)."""
    return _COPY.get(lang, _COPY["en"]).get(key, _COPY["en"][key])


# ── Small local helpers (kept here so the service is self-contained) ────────


def _wa_hash(wa_id: str) -> str:
    """Opaque digest of a wa_id — the raw number never becomes a cache key."""
    return hashlib.sha256(wa_id.encode()).hexdigest()


def _redact(wa_id: str) -> str:
    """Last-4-only form for logs — never log a full WhatsApp number."""
    return "***" if not wa_id or len(wa_id) <= 4 else f"...{wa_id[-4:]}"


def _skey(wa_id: str) -> str:
    return f"{_BOOKING_KEY_PREFIX}:{_wa_hash(wa_id)}"


async def _load_session(redis: Any, wa_id: str) -> Optional[dict]:
    raw = await redis.get(_skey(wa_id))
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


async def _save_session(redis: Any, wa_id: str, data: dict) -> None:
    await redis.setex(_skey(wa_id), _SESSION_TTL_SECONDS, json.dumps(data))


async def _clear_session(redis: Any, wa_id: str) -> None:
    await redis.delete(_skey(wa_id))


def _reply_id(message: WhatsAppInboundMessage) -> str:
    """Return the tapped interactive reply id (list_reply / button_reply)."""
    inter = message.interactive
    if inter is not None:
        reply = inter.button_reply or inter.list_reply
        if reply is not None and reply.id:
            return reply.id
    return ""


def _is_booking_trigger(message: WhatsAppInboundMessage) -> bool:
    """Cheap keyword gate for a cold "book appointment" start (no session).

    Deliberately narrow — ``"book"`` is a strong booking verb, and we require a
    verb for ``"appointment"`` so "OPD/appointment timings" info questions fall
    through to Aria instead of hijacking into the booking flow.
    """
    t = (message.extract_text() or "").lower()
    if not t:
        return False
    if "book" in t or "बुक" in t:
        return True
    if ("appointment" in t or "अपॉइंटमेंट" in t) and any(
        v in t for v in ("want", "need", "make", "schedule", "get", "fix", "चाहिए", "लेना")
    ):
        return True
    return False


_CANCEL_VERBS = ("cancel", "रद्द", "कैंसिल", "कैंसल")


def wants_cancellation(text: str) -> bool:
    """True when ``text`` carries a cancel verb (EN/HI, romanised or not).

    Public so the Aria adapter can split its LLM ``appointment`` intent —
    which covers book *and* cancel — into the right flow for phrasings the
    stricter :func:`_is_cancel_trigger` keyword gate didn't claim
    (e.g. "I want to cancel" with no booking noun).
    """
    t = (text or "").lower()
    return any(v in t for v in _CANCEL_VERBS)


_RESCHEDULE_VERBS = ("reschedule", "re-schedule", "postpone", "prepone", "change", "बदल", "टाल")

# Booking-ish nouns shared by the cancel/reschedule keyword gates.
_MANAGE_NOUNS = ("appointment", "booking", "token", "consult", "अपॉइंटमेंट", "बुकिंग", "टोकन", "परामर्श")


def wants_reschedule(text: str) -> bool:
    """True when ``text`` carries a reschedule verb (EN/HI, romanised or not).

    Public for the same reason as :func:`wants_cancellation` — the Aria
    adapter splits its LLM ``appointment`` intent with it.
    """
    t = (text or "").lower()
    return any(v in t for v in _RESCHEDULE_VERBS)


def _is_cancel_trigger(message: WhatsAppInboundMessage) -> bool:
    """Cheap keyword gate for a cold "cancel my appointment" start.

    Requires a cancel verb *and* a booking-ish noun so a bare "cancel" reply
    (which belongs to whatever live flow prompted it) never cold-starts this
    flow. Checked *before* :func:`_is_booking_trigger` in the dispatcher —
    "cancel my booking" contains "book" and would otherwise start a fresh
    booking instead of ending one.
    """
    t = (message.extract_text() or "").lower()
    if not t or not wants_cancellation(t):
        return False
    return any(n in t for n in _MANAGE_NOUNS)


_LIST_TERMS = (
    "my appointment", "my appointments", "appointment list", "upcoming appointment",
    "मेरी अपॉइंटमेंट", "मेरे अपॉइंटमेंट", "अपॉइंटमेंट लिस्ट", "अपॉइंटमेंट सूची",
)
_LIST_VERBS = ("show", "list", "view", "see", "check", "दिखा", "देख")


def wants_appointment_list(text: str) -> bool:
    """True for "show me my appointments"-shaped requests (EN/HI).

    Public for the same reason as :func:`wants_cancellation` — the Aria
    adapter splits its LLM ``appointment`` intent with it. A booking verb
    anywhere in the text always wins ("book my appointment" is a booking,
    not a listing), so this stays safe regardless of check ordering.
    """
    t = (text or "").lower()
    if not t or "book" in t or "बुक" in t:
        return False
    if any(p in t for p in _LIST_TERMS):
        return True
    return ("appointment" in t or "अपॉइंटमेंट" in t) and any(v in t for v in _LIST_VERBS)


def _is_reschedule_trigger(message: WhatsAppInboundMessage) -> bool:
    """Cheap keyword gate for a cold "reschedule my appointment" start.

    Same verb+noun shape as :func:`_is_cancel_trigger`, and for the same
    ordering reason: "reschedule" contains "schedule", one of
    :func:`_is_booking_trigger`'s verbs — checked first, a reschedule request
    would cold-start a brand-new booking instead of moving the existing one.
    """
    t = (message.extract_text() or "").lower()
    if not t or not wants_reschedule(t):
        return False
    return any(n in t for n in _MANAGE_NOUNS)


# ── DB lookups ──────────────────────────────────────────────────────────────


async def _top_specialties(db: AsyncSession, limit: int = 9) -> list[Specialty]:
    """Specialties that have at least one active doctor, by sort order."""
    active_spec_ids = select(Doctor.specialty_id).where(Doctor.is_active.is_(True))
    rows = (
        await db.execute(
            select(Specialty)
            .where(Specialty.id.in_(active_spec_ids))
            .order_by(Specialty.sort_order.asc(), Specialty.name_en.asc())
            .limit(limit)
        )
    ).scalars().all()
    return list(rows)


async def _load_doctor(db: AsyncSession, doctor_id: UUID) -> Optional[dict]:
    """Name / specialty / city / fee for one doctor — for the session + summary."""
    row = (
        await db.execute(
            select(Doctor, Specialty, Hospital)
            .join(Specialty, Specialty.id == Doctor.specialty_id)
            .join(Hospital, Hospital.id == Doctor.hospital_id)
            .where(Doctor.id == doctor_id)
        )
    ).first()
    if row is None:
        return None
    doc, spec, hosp = row
    return {
        "doctor_id": str(doc.id),
        "doctor_name": doc.full_name,
        "specialty": spec.name_en,
        "city": hosp.city,
        "hospital": hosp.name_en,
        "fee": int(doc.consultation_fee_inr or 0),
    }


async def _resolve_patient_name(db: AsyncSession, wa_id: str, contact_name: Optional[str]) -> str:
    """Zero-typing name: linked patient → WhatsApp profile name → default."""
    patient = await whatsapp_identity_service.linked_patient(db, wa_id)
    # The placeholder "Patient 1234" auto-name isn't worth using.
    if patient and patient.full_name and not patient.full_name.startswith("Patient "):
        return patient.full_name[:120]
    if contact_name and len(contact_name.strip()) >= 2:
        return contact_name.strip()[:120]
    return "WhatsApp Patient"


# ── Identity gate: whom is this appointment for? ────────────────────────────
#
# Runs once at every booking entry point (cold "book appointment" start AND a
# doctor tapped straight from an Aria search list) before the first booking
# step. Reschedule/cancel never pass through it — they act on an existing
# appointment whose patient is fixed.


def _display_name(name: Optional[str], contact_name: Optional[str]) -> str:
    """Placeholder-safe display form of a roster name."""
    n = (name or "").strip()
    if n and not n.startswith("Patient "):
        return n[:120]
    if contact_name and len(contact_name.strip()) >= 2:
        return contact_name.strip()[:120]
    return n or "WhatsApp Patient"


async def _ensure_patient_selected(
    db: AsyncSession, redis: Any, wa_id: str, session: dict
) -> bool:
    """Resolve WHO the booking is for before any booking step runs.

    Returns ``True`` when the patient is resolved (``session["patient_id"]``
    set) and the flow may continue. Returns ``False`` when a prompt was just
    sent — the member picker (>1 patient on this number) or the first
    onboarding question (no patient at all) — and the flow is paused until
    the contact answers.
    """
    from app.services import booking_identity

    if session.get("patient_id"):
        return True
    lang = session["lang"]
    phone = whatsapp_identity_service.to_mobile_format(wa_id)
    roster = await booking_identity.roster(phone, db)

    if not roster:
        # First-time user: register (name → DOB/age → consent) before booking.
        session["step"] = STEP_REG_NAME
        await _save_session(redis, wa_id, session)
        await whatsapp_service.send_text(db, wa_id, _t(lang, "reg_name_prompt"))
        return False

    if len(roster) == 1:
        session["patient_id"] = roster[0]["id"]
        session["patient_name"] = _display_name(roster[0]["name"], session.get("contact_name"))
        return True

    # Multiple patients under one number — never guess; ask every booking.
    session["step"] = STEP_MEMBER
    # id → name map doubles as the tap-ownership check (only ids we listed
    # for THIS wa_id are selectable), same boundary as the manage flows.
    session["members"] = {p["id"]: p["name"] for p in roster[:10]}
    rows = []
    for i, p in enumerate(roster[:10]):
        desc = _t(lang, "member_main_tag") if i == 0 else (
            f"Age {p['age']}" if p.get("age") is not None and lang == "en"
            else (f"आयु {p['age']}" if p.get("age") is not None else "")
        )
        rows.append(
            {
                "id": f"{_ID_PREFIX}member:{p['id']}",
                "title": p["name"][:24],
                **({"description": desc[:72]} if desc else {}),
            }
        )
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "member_prompt"),
        button_text=_t(lang, "member_button"),
        rows=rows,
        section_title=_t(lang, "member_section"),
    )
    return False  # a prompt was sent; flow paused until the contact answers


async def _resume_flow(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Continue to the step the booking was headed for before the identity
    gate paused it (``resume`` is set at the entry point)."""
    if session.get("resume") == "type":
        await _send_type_picker(db, redis, wa_id, session)
    else:
        await _send_specialty_picker(db, redis, wa_id, session)


def _match_member_by_text(text: str, members: dict[str, str]) -> Optional[str]:
    """Typed (not tapped) member pick: exact or first-name match, else None."""
    t = (text or "").strip().lower()
    if not t:
        return None
    for pid, name in members.items():
        n = (name or "").strip().lower()
        if not n:
            continue
        if t == n or t == n.split()[0]:
            return pid
    return None


def _parse_dob_or_age(text: str) -> Optional[dict]:
    """Typed DOB or age → ``{"dob": iso, "age": int|None, "given": "dob"|"age"}``.

    Accepts *DD/MM/YYYY* (also ``-``/``.`` separators), ISO *YYYY-MM-DD*, or
    a bare age in years ("35", "35 years", "35 साल"). An age is converted to
    an approximate DOB (same month/day, N years back) so the patient row
    still gets a usable ``date_of_birth``. Returns ``None`` when nothing
    plausible parses — the flow re-asks instead of storing garbage.
    """
    import re
    from datetime import date as date_cls

    t = (text or "").strip()
    today = date_cls.today()

    def _valid(d: date_cls) -> bool:
        return date_cls(today.year - 120, 1, 1) < d <= today

    m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b", t)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dob = date_cls(year, month, day)
        except ValueError:
            return None
        return {"dob": dob.isoformat(), "age": None, "given": "dob"} if _valid(dob) else None

    m = re.search(r"\b(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})\b", t)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dob = date_cls(year, month, day)
        except ValueError:
            return None
        return {"dob": dob.isoformat(), "age": None, "given": "dob"} if _valid(dob) else None

    m = re.search(r"(?<!\d)(\d{1,3})(?!\d)", t)
    if m and not re.search(r"\d{4}", t):
        age = int(m.group(1))
        if 0 < age < 120:
            year = today.year - age
            try:
                dob = date_cls(year, today.month, today.day)
            except ValueError:  # Feb 29 birthday-of-today edge
                dob = date_cls(year, today.month, 28)
            return {"dob": dob.isoformat(), "age": age, "given": "age"}
    return None


def _reg_dob_label(session: dict, lang: str) -> str:
    """Human line for the confirm card — echoes what the contact gave."""
    if session.get("reg_given") == "age":
        return (f"आयु: *{session['reg_age']} वर्ष*" if lang == "hi"
                else f"Age: *{session['reg_age']} years*")
    from datetime import date as date_cls

    dob = date_cls.fromisoformat(session["reg_dob"])
    label = dob.strftime("%d %b %Y")
    return f"जन्म तिथि: *{label}*" if lang == "hi" else f"Date of birth: *{label}*"


async def _send_reg_confirm(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Details + explicit DPDP consent tap — confirming the typed DOB/age and
    authorising storage of the registration details in one gate."""
    lang = session["lang"]
    phone = whatsapp_identity_service.to_mobile_format(wa_id)
    body = _t(lang, "reg_confirm_prompt").format(
        name=session["reg_name"],
        phone=phone,
        dob_label=_reg_dob_label(session, lang),
    )
    session["step"] = STEP_REG_CONFIRM
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_buttons(
        db, wa_id,
        body_text=body,
        buttons=[
            {"id": f"{_ID_PREFIX}regok", "title": _t(lang, "reg_agree_btn")[:20]},
            {"id": f"{_ID_PREFIX}regedit", "title": _t(lang, "reg_edit_btn")[:20]},
            {"id": f"{_ID_PREFIX}cancel", "title": _t(lang, "cancel_btn")[:20]},
        ],
    )


async def _do_register(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> bool:
    """Consent tap → create the User + Patient and continue the booking.

    The consent tap on the details card is the DPDP capture moment: a
    timestamped, policy-versioned ``Consent(purpose="whatsapp_registration")``
    row plus an ``audit_logs`` row are written with the new patient. The
    phone comes from the ``wa_id`` (Meta-authenticated), never typed — the
    same "the number IS the identity" basis the whole WhatsApp channel rests
    on. Returns ``True`` on success (session now carries the patient),
    ``False`` after a failure reply.
    """
    import uuid as uuid_mod
    from datetime import date as date_cls, datetime, timezone

    from app.models.audit_log import AuditLog
    from app.models.consent import Consent
    from app.schemas.patient import DPDP_POLICY_VERSION
    from app.services import booking_identity

    lang = session["lang"]
    if not session.get("reg_name") or not session.get("reg_dob"):
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(lang, "expired"))
        return False
    phone = whatsapp_identity_service.to_mobile_format(wa_id)
    try:
        patient = await booking_identity.resolve_online_patient(
            db,
            phone=phone,
            patient_id=None,
            new_patient_name=session["reg_name"],
            new_patient_dob=date_cls.fromisoformat(session["reg_dob"]),
        )
        db.add(
            Consent(
                patient_id=patient.id,
                purpose="whatsapp_registration",
                version=DPDP_POLICY_VERSION,
                granted_at=datetime.now(timezone.utc),
                is_active=True,
            )
        )
        db.add(
            AuditLog(
                id=uuid_mod.uuid4(),
                user_id=None,  # webhook delivery — no authenticated actor
                action="whatsapp.registration.created",
                resource_type="patient",
                resource_id=patient.id,
                metadata_={"wa_id_suffix": _redact(wa_id), "policy_version": DPDP_POLICY_VERSION},
            )
        )
        # Link the wa_id so greetings/manage flows recognise them immediately.
        await whatsapp_identity_service.link_patient(db, wa_id, patient.id)
        await db.commit()
    except Exception as exc:
        await db.rollback()
        log.warning("whatsapp_registration_failed", wa_id_suffix=_redact(wa_id), error=str(exc))
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(lang, "reg_failed"))
        return False

    session["patient_id"] = str(patient.id)
    session["patient_name"] = session["reg_name"]
    await _save_session(redis, wa_id, session)
    log.info("whatsapp_registration_created", wa_id_suffix=_redact(wa_id))
    await whatsapp_service.send_text(
        db, wa_id, _t(lang, "reg_done").format(name=session["reg_name"])
    )
    return True


async def _handle_onboarding_text(
    db: AsyncSession, redis: Any, wa_id: str, session: dict, text: str
) -> None:
    """Consume a typed answer for the onboarding steps (name, then DOB/age)."""
    lang = session["lang"]
    step = session.get("step")
    if step == STEP_REG_NAME:
        name = (text or "").strip()
        # A name, not a sentence/number: 2-60 chars, has letters, no digits.
        if not (2 <= len(name) <= 60) or any(ch.isdigit() for ch in name) or len(name.split()) > 5:
            await whatsapp_service.send_text(db, wa_id, _t(lang, "reg_name_invalid"))
            return
        session["reg_name"] = name[:120]
        session["step"] = STEP_REG_DOB
        await _save_session(redis, wa_id, session)
        await whatsapp_service.send_text(
            db, wa_id, _t(lang, "reg_dob_prompt").format(name=session["reg_name"])
        )
        return
    # STEP_REG_DOB
    parsed = _parse_dob_or_age(text or "")
    if parsed is None:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "reg_dob_invalid"))
        return
    session["reg_dob"] = parsed["dob"]
    session["reg_age"] = parsed["age"]
    session["reg_given"] = parsed["given"]
    await _send_reg_confirm(db, redis, wa_id, session)


# ── Step senders (build + transport one interactive message) ────────────────


async def _send_specialty_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    specs = await _top_specialties(db)
    if not specs:
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "no_doctors"))
        await _clear_session(redis, wa_id)
        return
    lang = session["lang"]
    rows = [
        {"id": f"{_ID_PREFIX}spec:{s.slug}", "title": (s.name_hi if lang == "hi" else s.name_en)[:24]}
        for s in specs
    ]
    session["step"] = STEP_SPECIALTY
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "specialty_prompt"),
        button_text=_t(lang, "specialty_button"),
        rows=rows,
        section_title=_t(lang, "specialty_section"),
    )


async def _send_city_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    rows = [{"id": f"{_ID_PREFIX}city:{c}", "title": c} for c in _CITIES]
    session["step"] = STEP_CITY
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "city_prompt"),
        button_text=_t(lang, "city_button"),
        rows=rows,
        section_title=_t(lang, "city_section"),
    )


async def _send_doctor_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    docs = await aria_service.search_doctors_for_aria(
        db, specialty=session.get("specialty_slug"), city=session.get("city"), query=None, limit=10
    )
    if not docs:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_doctors"))
        await _clear_session(redis, wa_id)
        return
    rows = [
        {
            "id": f"{_ID_PREFIX}doc:{d.id}",
            "title": d.full_name[:24],
            "description": f"{d.specialty} • ₹{d.consultation_fee} • {d.rating}★"[:72],
        }
        for d in docs
    ]
    session["step"] = STEP_DOCTOR
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "doctor_prompt"),
        button_text=_t(lang, "doctor_button"),
        rows=rows,
        section_title=_t(lang, "doctor_section"),
    )


async def _send_type_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Ask OPD (hospital visit) vs tele-consultation — both flows exist in the
    system and use the same slots; this only stamps the appointment mode."""
    lang = session["lang"]
    session["step"] = STEP_TYPE
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_buttons(
        db, wa_id,
        body_text=_t(lang, "type_prompt"),
        buttons=[
            {"id": f"{_ID_PREFIX}type:opd", "title": _t(lang, "type_opd_btn")[:20]},
            {"id": f"{_ID_PREFIX}type:teleconsult", "title": _t(lang, "type_tele_btn")[:20]},
        ],
    )


async def _send_opd_session_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """OPD = first-come token queue: pick an OpdSession (day + time block), not a
    fixed slot. A token is issued on Confirm via ``book_opd_token``."""
    from datetime import date as date_cls, timedelta

    lang = session["lang"]
    today = date_cls.today()
    data = await opd_booking_service.list_doctor_sessions(
        UUID(session["doctor_id"]), today, today + timedelta(days=14), db
    )
    sessions = [s for s in data.get("opd_sessions", []) if not s.get("is_full") and s.get("tokens_remaining", 0) > 0]
    if not sessions:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_opd_sessions"))
        await _clear_session(redis, wa_id)
        return
    rows = [
        {
            "id": f"{_ID_PREFIX}opdsess:{s['id']}",
            "title": f"{s['weekday']} {s['session_date'][5:]} {s['start_time']}"[:24],
            "description": (
                f"{s['tokens_remaining']} tokens left · {s['start_time']}–{s['end_time']}"
                if lang == "en"
                else f"{s['tokens_remaining']} टोकन शेष · {s['start_time']}–{s['end_time']}"
            )[:72],
        }
        for s in sessions[:10]
    ]
    session["step"] = STEP_OPD_SESSION
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "opd_session_prompt"),
        button_text=_t(lang, "opd_session_button"),
        rows=rows,
        section_title=_t(lang, "opd_session_section"),
    )


async def _send_date_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    dates = await aria_service.list_available_dates_for_aria(db, UUID(session["doctor_id"]))
    if not dates:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_dates"))
        await _clear_session(redis, wa_id)
        return
    rows = [
        {
            "id": f"{_ID_PREFIX}date:{d['date']}",
            "title": f"{d['weekday']} {d['date'][5:]}"[:24],
            "description": (f"{d['slot_count']} slots" if lang == "en" else f"{d['slot_count']} समय")[:72],
        }
        for d in dates[:10]
    ]
    session["step"] = STEP_DATE
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "date_prompt"),
        button_text=_t(lang, "date_button"),
        rows=rows,
        section_title=_t(lang, "date_section"),
    )


async def _send_slot_picker(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    from datetime import date as date_cls

    slots = await aria_service.list_slots_for_aria(
        db, UUID(session["doctor_id"]), date_cls.fromisoformat(session["date"])
    )
    if not slots:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_slots"))
        await _send_date_picker(db, redis, wa_id, session)
        return
    rows = [
        {"id": f"{_ID_PREFIX}slot:{s.id}", "title": f"{s.start_time}–{s.end_time}"[:24]}
        for s in slots[:10]
    ]
    session["step"] = STEP_SLOT
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "slot_prompt"),
        button_text=_t(lang, "slot_button"),
        rows=rows,
        section_title=_t(lang, "slot_section"),
    )


async def _send_confirm(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    is_opd = session.get("appt_type") == "opd"
    mode = _t(lang, "type_opd_label" if is_opd else "type_tele_label")
    # OPD shows the session block + a token note (no fixed time); tele shows the
    # chosen date + slot time.
    if is_opd:
        schedule = (
            f"🎟️ {'टोकन (पहले-आओ-पहले-पाओ)' if lang == 'hi' else 'Token (first-come, first-served)'}\n"
            f"📅 {session.get('opd_session_label', '')}"
        )
    else:
        schedule = f"📅 {session['date']}\n🕐 {session['slot_label']}"

    # Reschedule reuses this confirm step verbatim except the headline — the
    # patient is confirming a *new time* for an existing visit, not a new visit.
    headline_hi = (
        _t("hi", "resch_confirm_prompt")
        if session.get("mode") == "reschedule"
        else "🧾 *अपने अपॉइंटमेंट की पुष्टि करें*"
    )
    headline_en = (
        _t("en", "resch_confirm_prompt")
        if session.get("mode") == "reschedule"
        else "🧾 *Confirm your appointment*"
    )
    # The selected patient's name is booking-scoped by design: only these
    # flow steps name them; general conversation addresses the main account
    # holder (see module docstring).
    patient_line_hi = f"🙋 मरीज़: *{session['patient_name']}*\n" if session.get("patient_name") else ""
    patient_line_en = f"🙋 Patient: *{session['patient_name']}*\n" if session.get("patient_name") else ""
    if lang == "hi":
        body = (
            f"{headline_hi}\n\n"
            f"{patient_line_hi}"
            f"👨‍⚕️ *{session['doctor_name']}*\n"
            f"🏥 {session.get('hospital', '')} ({session.get('city', '')})\n"
            f"🩺 {mode}\n"
            f"{schedule}\n"
            f"💰 ₹{session.get('fee', 0)}\n\n"
            f"🔒 पुष्टि करने पर आप इस अपॉइंटमेंट के लिए अपनी जानकारी साझा करने हेतु सहमति देते हैं "
            f"(DPDP Act 2023 — केवल इसी उद्देश्य के लिए)।"
        )
    else:
        body = (
            f"{headline_en}\n\n"
            f"{patient_line_en}"
            f"👨‍⚕️ *{session['doctor_name']}*\n"
            f"🏥 {session.get('hospital', '')} ({session.get('city', '')})\n"
            f"🩺 {mode}\n"
            f"{schedule}\n"
            f"💰 ₹{session.get('fee', 0)}\n\n"
            f"🔒 By tapping *Confirm* you agree to share your details to book this "
            f"appointment (DPDP Act 2023 — used only for this purpose)."
        )
    session["step"] = STEP_CONFIRM
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_buttons(
        db, wa_id,
        body_text=body,
        buttons=[
            {"id": f"{_ID_PREFIX}confirm", "title": _t(lang, "confirm_btn")[:20]},
            {"id": f"{_ID_PREFIX}cancel", "title": _t(lang, "cancel_btn")[:20]},
        ],
    )


# ── Manage flows: cancel + reschedule (Phase 8 — web ManageBookingFlow parity) ─


def _manage_row_label(appt: dict, lang: str, *, show_patient: bool = False) -> str:
    """One-line summary of an appointment for the confirm prompt.

    ``show_patient`` prefixes whose appointment it is — set when the number's
    bookings span more than one family member, so "cancel the first one" can
    never silently hit the wrong person's visit.
    """
    kind = (
        ("OPD" if appt["appt_type"] == "opd" else "वीडियो परामर्श")
        if lang == "hi"
        else ("OPD" if appt["appt_type"] == "opd" else "Video consult")
    )
    label = f"{appt['doctor_name']} — {appt['date']} {appt['time']} ({kind})"
    if show_patient and appt.get("patient_name"):
        label = (
            f"{appt['patient_name']} के लिए: {label}" if lang == "hi"
            else f"For {appt['patient_name']}: {label}"
        )
    return label


async def _gather_managed_appts(db: AsyncSession, wa_id: str) -> list[dict]:
    """Every upcoming active appointment reachable from this number.

    The number is the unique identifier, but it can anchor appointments under
    three identities, all of which must be unioned (deduped by appointment id):

      1. the 12-digit ``wa_id`` itself — WhatsApp-originated bookings created
         their ``User`` under it;
      2. the bare 10-digit mobile — portal-registered patients;
      3. **verified accounts only**: the mobile on the linked patient's own
         ``User`` row (the Phase 2 link is OTP-derived, so its patient may be
         registered under yet another format of the same number). This is what
         makes a verified contact's list *complete* — every doctor they hold a
         booking with, regardless of which channel booked it.
    """
    phones: list[str] = [wa_id]
    bare_mobile = whatsapp_identity_service.to_mobile_format(wa_id)
    if bare_mobile != wa_id:
        phones.append(bare_mobile)

    patient = await whatsapp_identity_service.linked_patient(db, wa_id)
    if patient is not None and patient.user_id is not None:
        from app.models.user import User

        user = await db.get(User, patient.user_id)
        if user is not None and user.mobile and user.mobile not in phones:
            phones.append(user.mobile)

    appts: list[dict] = []
    seen: set[str] = set()
    for phone in phones:
        for a in await aria_service.find_appointments_for_management(db, phone=phone):
            key = str(a["id"])
            if key not in seen:
                seen.add(key)
                appts.append(a)
    return appts


async def _send_manage_picker(
    db: AsyncSession, redis: Any, wa_id: str, session: dict, *, action: str
) -> None:
    """List the contact's active appointments as tap-to-act rows.

    ``action`` is ``"cxl"`` (cancel) or ``"rs"`` (reschedule) — it namespaces
    the row ids and picks the prompt copy; everything else is shared. Same
    lookup the web widget's phone step uses — the ``wa_id`` is already the
    phone, so WhatsApp skips the "enter your number" step entirely.
    Appointment coverage comes from :func:`_gather_managed_appts` (all number
    formats + the verified link's registered mobile).
    """
    lang = session["lang"]
    appts = await _gather_managed_appts(db, wa_id)
    if not appts:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_active_appts"))
        await _clear_session(redis, wa_id)
        return
    # Bookings for more than one family member on this number → every row and
    # confirm label says whose visit it is, so the tap can't hit the wrong
    # person's appointment.
    holders = {a.get("patient_name") for a in appts[:10] if a.get("patient_name")}
    multi_holder = len(holders) > 1
    rows = [
        {
            "id": f"{_ID_PREFIX}{action}:{a['id']}",
            "title": a["doctor_name"][:24],
            "description": (
                f"{a['date']} {a['time']} · "
                + (("OPD" if a["appt_type"] == "opd" else "वीडियो") if lang == "hi"
                   else ("OPD" if a["appt_type"] == "opd" else "Video"))
                + (f" · {a['patient_name'].split()[0]}" if multi_holder and a.get("patient_name") else "")
            )[:72],
        }
        for a in appts[:10]
    ]
    session["step"] = STEP_CANCEL_PICK if action == "cxl" else STEP_RESCH_PICK
    # The id → details map doubles as the ownership check: only ids we listed
    # for THIS wa_id are actionable from the later steps. ``appt_type`` /
    # ``doctor_id`` are carried for the reschedule leg (mode is fixed, the
    # new target must come from the same doctor's sessions/slots).
    session["manage_appts"] = {
        str(a["id"]): {
            "label": _manage_row_label(a, lang, show_patient=multi_holder),
            "appt_type": a["appt_type"],
            "doctor_id": str(a["doctor_id"]),
            "patient_name": a.get("patient_name"),
        }
        for a in appts[:10]
    }
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_list(
        db, wa_id,
        body_text=_t(lang, "cancel_pick_prompt" if action == "cxl" else "resch_pick_prompt"),
        button_text=_t(lang, "cancel_pick_button"),
        rows=rows,
        section_title=_t(lang, "cancel_pick_section"),
    )


async def _send_cancel_confirm(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Yes/Keep gate — the explicit tap is the human confirmation moment."""
    lang = session["lang"]
    label = session.get("cancel_appt_label", "")
    if lang == "hi":
        body = (
            f"⚠️ *यह अपॉइंटमेंट रद्द करें?*\n\n"
            f"🗓️ {label}\n\n"
            f"रद्द करने के बाद यह स्लॉट किसी और को दिया जा सकता है।"
        )
    else:
        body = (
            f"⚠️ *Cancel this appointment?*\n\n"
            f"🗓️ {label}\n\n"
            f"Once cancelled, this slot may be offered to another patient."
        )
    session["step"] = STEP_CANCEL_CONFIRM
    await _save_session(redis, wa_id, session)
    await whatsapp_service.send_interactive_buttons(
        db, wa_id,
        body_text=body,
        buttons=[
            {"id": f"{_ID_PREFIX}cxlyes", "title": _t(lang, "cancel_yes_btn")[:20]},
            {"id": f"{_ID_PREFIX}cxlno", "title": _t(lang, "cancel_keep_btn")[:20]},
        ],
    )


async def _do_cancel(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Confirmed tap → cancel via the same service call the web endpoint uses.

    ``cancel_via_aria`` already returns a localized, patient-facing success or
    failure message, so it is relayed verbatim — identical to how the booking
    leg relays ``book_via_aria``'s message.
    """
    lang = session["lang"]
    appt_id = session.get("cancel_appt_id")
    # Ownership check: the id must be one this flow listed for this wa_id.
    if not appt_id or appt_id not in session.get("manage_appts", {}):
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(lang, "cancel_expired"))
        return
    label = session["manage_appts"][appt_id]["label"]
    result = await aria_service.cancel_via_aria(
        db, UUID(appt_id), "Cancelled via WhatsApp", lang
    )
    await _clear_session(redis, wa_id)
    if result.success:
        # WhatsApp-styled confirmation card; the shared ``result.message`` is
        # plain prose meant for the web widget. Failures relay the shared
        # message — it carries the domain-specific reason.
        msg = (
            f"✅ *अपॉइंटमेंट रद्द कर दी गई*\n\n"
            f"🗓️ {label}\n\n"
            f"{_t('hi', 'book_hint')}\n{_t('hi', 'support_footer')}"
            if lang == "hi"
            else f"✅ *Appointment cancelled*\n\n"
            f"🗓️ {label}\n\n"
            f"{_t('en', 'book_hint')}\n{_t('en', 'support_footer')}"
        )
    else:
        msg = result.message
    await whatsapp_service.send_text(db, wa_id, msg)
    log.info(
        "whatsapp_cancel_result",
        wa_id_suffix=_redact(wa_id),
        success=result.success,
    )


async def _do_reschedule(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Confirmed tap → cancel-and-rebook via the same call the web endpoint uses.

    ``reschedule_via_aria`` enforces the exactly-one-of slot/session contract
    and returns a localized message with the fresh booking reference; the OPD
    leg's new token number is appended here (the shared message omits it, but
    the WhatsApp booking leg always surfaces tokens — keep the channel
    consistent).
    """
    lang = session["lang"]
    appt_id = session.get("resch_appt_id")
    # Ownership check — same boundary as the cancel leg.
    if not appt_id or appt_id not in session.get("manage_appts", {}):
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(lang, "resch_expired"))
        return
    is_opd = session.get("appt_type") == "opd"
    target = session.get("opd_session_id") if is_opd else session.get("slot_id")
    if not target:
        # Mode/target mismatch can only come from a stale or tampered session —
        # treat like any other dead manage session rather than crash unreplied.
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(lang, "resch_expired"))
        return
    body = AriaRescheduleRequest(
        appointment_id=UUID(appt_id),
        slot_id=None if is_opd else UUID(target),
        session_id=UUID(target) if is_opd else None,
        language=lang,
    )
    result = await aria_service.reschedule_via_aria(db, body)
    await _clear_session(redis, wa_id)
    if result.success:
        # New-schedule line mirrors the confirm card the patient just saw.
        if is_opd:
            schedule = f"🎟️ {session.get('opd_session_label', '')}"
        else:
            schedule = f"📅 {session.get('date', '')} · 🕐 {session.get('slot_label', '')}"
        token_line = ""
        if result.token_number is not None:
            eta = result.estimated_visit_time or ""
            eta_hm = eta[11:16] if len(eta) >= 16 else eta  # ISO datetime → HH:MM
            token_line = (
                f"🎟️ टोकन *#{result.token_number}* · अनुमानित समय ~{eta_hm}\n"
                if lang == "hi"
                else f"🎟️ Token *#{result.token_number}* · estimated visit ~{eta_hm}\n"
            )
        ref_line = (
            (
                f"🆔 नया बुकिंग रेफ़रेंस: *{result.booking_reference}*\n"
                if lang == "hi"
                else f"🆔 New booking reference: *{result.booking_reference}*\n"
            )
            if result.booking_reference
            else ""
        )
        msg = (
            f"✅ *अपॉइंटमेंट का समय बदल गया!*\n\n"
            f"👨‍⚕️ *{session.get('doctor_name', '')}*\n"
            f"{schedule}\n"
            f"{token_line}{ref_line}\n"
            f"{_t('hi', 'manage_hint')}\n{_t('hi', 'support_footer')}"
            if lang == "hi"
            else f"✅ *Appointment rescheduled!*\n\n"
            f"👨‍⚕️ *{session.get('doctor_name', '')}*\n"
            f"{schedule}\n"
            f"{token_line}{ref_line}\n"
            f"{_t('en', 'manage_hint')}\n{_t('en', 'support_footer')}"
        )
    else:
        msg = result.message
    await whatsapp_service.send_text(db, wa_id, msg)
    log.info(
        "whatsapp_reschedule_result",
        wa_id_suffix=_redact(wa_id),
        success=result.success,
    )


async def _do_book(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Confirm tap → book. OPD issues a queue token; tele books a fixed slot."""
    if session.get("appt_type") == "opd":
        await _book_opd_token(db, redis, wa_id, session)
    else:
        await _book_tele_slot(db, redis, wa_id, session)


async def _book_tele_slot(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    lang = session["lang"]
    name = session.get("patient_name") or await _resolve_patient_name(
        db, wa_id, session.get("contact_name")
    )
    # The identity gate's pick rides along as patient_id — ``book_via_aria``
    # re-validates it against this phone's roster (resolve_online_patient)
    # before booking, so the write lands strictly on the selected patient.
    patient_id = session.get("patient_id")
    req = AriaBookingRequest(
        doctor_id=UUID(session["doctor_id"]),
        slot_id=UUID(session["slot_id"]),
        chief_complaint=_DEFAULT_COMPLAINT,
        patient_name=name,
        # Convert the 12-digit wa_id to the portal's bare-10-digit mobile
        # format so this booking links to an existing portal account
        # instead of creating an orphan Patient (M19.9 sync bug).
        patient_phone=whatsapp_identity_service.to_mobile_format(wa_id),
        patient_id=UUID(patient_id) if patient_id else None,
        appt_type="teleconsult",
        language=lang,
        consent_given=True,  # the Confirm tap IS the consent + HITL gate
    )
    result = await aria_service.book_via_aria(db, req)
    await _clear_session(redis, wa_id)
    if result.success:
        # Compose the WhatsApp confirmation card here rather than relaying
        # ``result.message`` — that string is shared with the web widget,
        # where phone-style bold/emoji layout would be wrong. Failure
        # messages ARE relayed: they carry the domain-specific reason.
        patient_line = f"🙋 {'मरीज़' if lang == 'hi' else 'Patient'}: *{name}*\n" if name else ""
        if lang == "hi":
            msg = (
                f"✅ *अपॉइंटमेंट कन्फर्म!*\n\n"
                f"{patient_line}"
                f"👨‍⚕️ *{session['doctor_name']}*\n"
                f"🏥 {session.get('hospital', '')} ({session.get('city', '')})\n"
                f"📅 {session.get('date', '')}\n"
                f"🕐 {session.get('slot_label', '')}\n"
                + (f"🆔 बुकिंग रेफ़रेंस: *{result.booking_reference}*\n" if result.booking_reference else "")
                + f"\n{_t('hi', 'manage_hint')}\n{_t('hi', 'support_footer')}"
            )
        else:
            msg = (
                f"✅ *Appointment confirmed!*\n\n"
                f"{patient_line}"
                f"👨‍⚕️ *{session['doctor_name']}*\n"
                f"🏥 {session.get('hospital', '')} ({session.get('city', '')})\n"
                f"📅 {session.get('date', '')}\n"
                f"🕐 {session.get('slot_label', '')}\n"
                + (f"🆔 Booking reference: *{result.booking_reference}*\n" if result.booking_reference else "")
                + f"\n{_t('en', 'manage_hint')}\n{_t('en', 'support_footer')}"
            )
    else:
        msg = result.message
    await whatsapp_service.send_text(db, wa_id, msg)
    log.info(
        "whatsapp_booking_result",
        wa_id_suffix=_redact(wa_id),
        success=result.success,
        booking_reference=result.booking_reference,
    )


async def _book_opd_token(db: AsyncSession, redis: Any, wa_id: str, session: dict) -> None:
    """Issue an OPD queue token via ``opd_booking_service.book_opd_token``.

    First-come/first-served — the patient gets a token number + ETA, not a fixed
    time. The Confirm tap is the consent + HITL gate.
    """
    lang = session["lang"]
    name = session.get("patient_name") or await _resolve_patient_name(
        db, wa_id, session.get("contact_name")
    )
    phone = whatsapp_identity_service.to_mobile_format(wa_id)
    try:
        # ``book_opd_token(patient_id=…)`` loads the row without a phone-
        # ownership check, so the identity gate's pick is re-validated here
        # against this number's roster first (resolve_online_patient) — the
        # same server-side boundary the tele leg gets inside book_via_aria.
        patient_id: Optional[UUID] = None
        if session.get("patient_id"):
            from app.services import booking_identity

            patient = await booking_identity.resolve_online_patient(
                db, phone=phone, patient_id=UUID(session["patient_id"]),
                new_patient_name=None, new_patient_dob=None,
            )
            patient_id = patient.id
        res = await opd_booking_service.book_opd_token(
            db,
            UUID(session["opd_session_id"]),
            patient_id=patient_id,
            patient_name=name,
            # Convert the 12-digit wa_id to the portal's bare-10-digit
            # mobile format so this booking links to an existing portal
            # account instead of creating an orphan Patient (M19.9 sync bug).
            patient_phone=phone,
            chief_complaint=_DEFAULT_COMPLAINT,
        )
    except (PermissionError, ValueError, LookupError) as exc:
        # session filled between pick + confirm, closed, or vanished.
        await db.rollback()
        await _clear_session(redis, wa_id)
        msg = (
            "⚠️ *यह OPD सत्र अभी बुक नहीं हो सका* — शायद अभी-अभी भर गया।\n\n"
            "कृपया दूसरा सत्र चुनें।\n\n" + _t("hi", "support_footer")
            if lang == "hi"
            else "⚠️ *Couldn't book that OPD session* — it may have just filled up.\n\n"
            "Please pick another session.\n\n" + _t("en", "support_footer")
        )
        await whatsapp_service.send_text(db, wa_id, msg)
        log.warning("whatsapp_opd_book_failed", wa_id_suffix=_redact(wa_id), error=str(exc))
        return

    await _clear_session(redis, wa_id)
    token = res["token_number"]
    qpos = res.get("queue_position", token)
    eta = res.get("estimated_visit_time", "")
    eta_hm = eta[11:16] if len(eta) >= 16 else eta  # ISO datetime → HH:MM
    patient_line = f"🙋 {'मरीज़' if lang == 'hi' else 'Patient'}: *{name}*\n" if name else ""
    if lang == "hi":
        msg = (
            f"✅ *OPD टोकन बुक हो गया!*\n\n"
            f"{patient_line}"
            f"🎟️ टोकन *#{token}*\n"
            f"👨‍⚕️ *{res['doctor_name']}*\n"
            f"📅 {res['session_date']}, {res['start_time']} बजे से\n"
            f"⏳ कतार में स्थान: {qpos} · अनुमानित समय ~{eta_hm}\n\n"
            f"🕐 कृपया *15 मिनट पहले* पहुँचें।\n\n"
            f"{_t('hi', 'manage_hint')}\n{_t('hi', 'support_footer')}"
        )
    else:
        msg = (
            f"✅ *OPD token booked!*\n\n"
            f"{patient_line}"
            f"🎟️ Token *#{token}*\n"
            f"👨‍⚕️ *{res['doctor_name']}*\n"
            f"📅 {res['session_date']}, from {res['start_time']}\n"
            f"⏳ Queue position: {qpos} · estimated visit ~{eta_hm}\n\n"
            f"🕐 Please arrive *15 minutes early*.\n\n"
            f"{_t('en', 'manage_hint')}\n{_t('en', 'support_footer')}"
        )
    await whatsapp_service.send_text(db, wa_id, msg)
    log.info("whatsapp_booking_result", wa_id_suffix=_redact(wa_id), success=True, appt_type="opd", token_number=token)


# ── Public entrypoints ──────────────────────────────────────────────────────


async def start_booking(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage, contact_name: Optional[str] = None
) -> None:
    """Kick off a fresh booking session — identity gate first, then specialty."""
    wa_id = message.from_
    lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
    session = {
        "step": STEP_SPECIALTY, "lang": lang, "contact_name": contact_name,
        "strays": 0, "resume": "specialty",
    }
    if not await _ensure_patient_selected(db, redis, wa_id, session):
        return  # member picker / onboarding prompt sent; flow resumes on reply
    await _send_specialty_picker(db, redis, wa_id, session)


async def start_cancellation(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage
) -> None:
    """Kick off a cancellation session at the pick-appointment step."""
    wa_id = message.from_
    lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
    session = {"step": STEP_CANCEL_PICK, "lang": lang, "strays": 0}
    await _send_manage_picker(db, redis, wa_id, session, action="cxl")


async def start_reschedule(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage
) -> None:
    """Kick off a reschedule session at the pick-appointment step."""
    wa_id = message.from_
    lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
    session = {"step": STEP_RESCH_PICK, "lang": lang, "strays": 0}
    await _send_manage_picker(db, redis, wa_id, session, action="rs")


async def send_appointment_list(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage
) -> None:
    """Send the full "my appointments" card — every upcoming booking, every
    doctor, one numbered entry each.

    Read-only (no Redis session): the reply is a plain card, not a picker.
    A verified number (Phase 2 link) gets *complete* coverage via
    :func:`_gather_managed_appts` — including bookings made on the portal
    under a different format of the same number; an unverified one still
    sees everything its own number anchors. Capped at 10 entries (with an
    "…and N more" line) so the card stays phone-readable.
    """
    wa_id = message.from_
    lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
    appts = await _gather_managed_appts(db, wa_id)
    if not appts:
        await whatsapp_service.send_text(db, wa_id, _t(lang, "no_active_appts"))
        return

    # Family numbers hold several people's bookings — say whose each is.
    holders = {a.get("patient_name") for a in appts[:10] if a.get("patient_name")}
    multi_holder = len(holders) > 1
    lines = [_t(lang, "list_title").format(count=len(appts))]
    for i, a in enumerate(appts[:10], start=1):
        kind = (
            ("OPD" if a["appt_type"] == "opd" else "वीडियो")
            if lang == "hi"
            else ("OPD" if a["appt_type"] == "opd" else "Video")
        )
        detail = f"    📅 {a['date']} · 🕐 {a['time']} · {kind}"
        if multi_holder and a.get("patient_name"):
            detail += (
                f"\n    🙋 {a['patient_name']} के लिए" if lang == "hi"
                else f"\n    🙋 For {a['patient_name']}"
            )
        if a.get("booking_reference"):
            detail += f"\n    🆔 {a['booking_reference']}"
        lines.append(f"\n{i}. 👨‍⚕️ *{a['doctor_name']}*\n{detail}")
    if len(appts) > 10:
        lines.append("\n" + _t(lang, "list_more").format(count=len(appts) - 10))
    lines.append(f"\n{_t(lang, 'manage_hint')}\n{_t(lang, 'support_footer')}")
    await whatsapp_service.send_text(db, wa_id, "\n".join(lines))
    log.info("whatsapp_appt_list_sent", wa_id_suffix=_redact(wa_id), count=len(appts))


async def handle_inbound_booking(
    db: AsyncSession, redis: Any, message: WhatsAppInboundMessage, contact_name: Optional[str] = None
) -> bool:
    """Route one inbound to the booking flow, if it belongs to it.

    Returns ``True`` when the booking flow consumed the message (so the router
    must not also hand it to Aria): a ``bk:`` tap was processed, an active
    session was advanced/nudged, or a cold "book appointment" started the flow.
    Returns ``False`` when there is no booking context — Aria still gets a turn.

    Never raises: the router's per-message try/except is the backstop, matching
    the fire-and-forget shape of the identity / no-show handlers.
    """
    wa_id = message.from_
    reply_id = _reply_id(message)
    session = await _load_session(redis, wa_id)

    # 1. A namespaced tap — always ours, even with no live session (a doctor
    #    tapped from an Aria search list starts a fresh booking here).
    if reply_id.startswith(_ID_PREFIX):
        await _dispatch_tap(db, redis, message, reply_id, session, contact_name)
        return True

    # 2. Free text / other reply while a booking is live.
    if session is not None:
        text = (message.extract_text() or "").lower().strip()
        if text in ("cancel", "stop", "रद्द", "cancel booking"):
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "cancelled"))
            return True
        # Onboarding steps are the flow's only typed answers — consume them
        # before the stray counter can misread a name/DOB as chit-chat. An
        # explicit "cancel/reschedule my appointment" still escapes (checked
        # first below): its verb+noun shape can never be a name or a DOB.
        if (
            session.get("step") in (STEP_REG_NAME, STEP_REG_DOB)
            and not _is_cancel_trigger(message)
            and not _is_reschedule_trigger(message)
        ):
            await _handle_onboarding_text(db, redis, wa_id, session, message.extract_text() or "")
            return True
        # A typed (not tapped) member pick — "Rohit" while the "who is this
        # appointment for?" list is open — resolves like the tap would.
        if session.get("step") == STEP_MEMBER:
            pid = _match_member_by_text(message.extract_text() or "", session.get("members", {}))
            if pid is not None:
                session["patient_id"] = pid
                session["patient_name"] = _display_name(
                    session["members"][pid], session.get("contact_name")
                )
                await _resume_flow(db, redis, wa_id, session)
                return True
        # An explicit "cancel/reschedule my appointment" always wins over
        # whatever flow is currently live — most often a booking session the
        # patient started earlier and abandoned (still inside its ~1h TTL).
        # Without this, that stale session swallows the request as a stray
        # nudge instead of ever reaching the trigger checks in step 3 below,
        # which looks to the patient like the bot ignored a reschedule/cancel
        # and left them stuck in an old booking flow.
        if _is_cancel_trigger(message):
            await _clear_session(redis, wa_id)
            await start_cancellation(db, redis, message)
            return True
        if _is_reschedule_trigger(message):
            await _clear_session(redis, wa_id)
            await start_reschedule(db, redis, message)
            return True
        session["strays"] = int(session.get("strays", 0)) + 1
        if session["strays"] >= _MAX_STRAYS:
            # Patient clearly wants to talk, not tap — hand back to Aria.
            await _clear_session(redis, wa_id)
            return False
        await _save_session(redis, wa_id, session)
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "stray"))
        return True

    # 3. Cold start. Cancel/reschedule are checked first — "cancel my booking"
    #    contains "book" and "reschedule" contains "schedule", so either would
    #    otherwise cold-start a fresh booking. The list check is order-safe
    #    (it refuses any text with a booking verb) but sits before booking so
    #    "show my appointments" never grows a booking-verb false positive.
    text = message.extract_text() or ""
    triggered = (
        _is_cancel_trigger(message)
        or _is_reschedule_trigger(message)
        or wants_appointment_list(text)
        or _is_booking_trigger(message)
    )
    if triggered:
        # Scope guardrails — "book appointment with Apollo hospital" must
        # never start a *Regency* flow, and neither may a vulgar/off-topic
        # request that happens to carry a booking verb ("book appointment
        # for boobs"). Fixed redirects, then claim the message so Aria
        # doesn't answer it a second time. Non-trigger texts fall through
        # to the Aria graph, whose classifier applies the same guards.
        from app.aria import guardrails, prompts as aria_prompts

        if guardrails.mentions_other_facility(text):
            wa_id = message.from_
            lang = await whatsapp_lang_service.resolve(redis, wa_id, text)
            await whatsapp_service.send_text(db, wa_id, _t(lang, "off_scope_facility"))
            log.info("whatsapp_off_scope_facility_blocked", wa_id_suffix=_redact(wa_id))
            return True
        if guardrails.is_off_topic(text):
            wa_id = message.from_
            lang = await whatsapp_lang_service.resolve(redis, wa_id, text)
            await whatsapp_service.send_text(
                db, wa_id, aria_prompts.template(aria_prompts.SCOPE_GUARD, lang)
            )
            log.info("whatsapp_off_topic_blocked", wa_id_suffix=_redact(wa_id))
            return True
        if _is_cancel_trigger(message):
            await start_cancellation(db, redis, message)
        elif _is_reschedule_trigger(message):
            await start_reschedule(db, redis, message)
        elif wants_appointment_list(text):
            await send_appointment_list(db, redis, message)
        else:
            await start_booking(db, redis, message, contact_name)
        return True

    return False


async def _dispatch_tap(
    db: AsyncSession,
    redis: Any,
    message: WhatsAppInboundMessage,
    reply_id: str,
    session: Optional[dict],
    contact_name: Optional[str],
) -> None:
    """Advance the state machine one step for a ``bk:`` interactive tap."""
    wa_id = message.from_
    # Strip the ``bk:`` prefix → "<kind>:<value>" (value may itself be empty).
    kind, _, value = reply_id[len(_ID_PREFIX):].partition(":")

    # Any tap (re)starts a fresh session baseline when none is live — e.g. a
    # doctor tapped straight from an Aria search list. Language comes from the
    # persisted per-conversation preference (set on the user's first message).
    if session is None:
        lang = await whatsapp_lang_service.resolve(redis, wa_id, message.extract_text() or "")
        session = {"lang": lang, "contact_name": contact_name, "strays": 0}
    session["strays"] = 0  # a valid tap resets the stray counter
    if contact_name and not session.get("contact_name"):
        session["contact_name"] = contact_name

    if kind == "cancel":
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "cancelled"))
        return

    if kind == "cxl":
        # Only ids from the picker this flow sent are actionable — a crafted
        # reply id for an appointment we never listed is treated as expired.
        known = session.get("manage_appts", {})
        if value not in known:
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "cancel_expired"))
            return
        session["cancel_appt_id"] = value
        session["cancel_appt_label"] = known[value]["label"]
        await _send_cancel_confirm(db, redis, wa_id, session)
        return

    if kind == "rs":
        # Same ownership boundary as the cancel leg.
        known = session.get("manage_appts", {})
        if value not in known:
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "resch_expired"))
            return
        picked = known[value]
        session["mode"] = "reschedule"
        session["resch_appt_id"] = value
        # Web-widget mode rule: the appointment keeps its type — OPD moves to
        # another OPD session, Teleconsult to another slot. No type picker.
        session["appt_type"] = picked["appt_type"]
        info = await _load_doctor(db, UUID(picked["doctor_id"]))
        if info is None:
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "no_doctors"))
            return
        session.update(info)  # doctor_id, doctor_name, specialty, city, hospital, fee
        if session["appt_type"] == "opd":
            await _send_opd_session_picker(db, redis, wa_id, session)
        else:
            await _send_date_picker(db, redis, wa_id, session)
        return

    if kind == "cxlyes":
        await _do_cancel(db, redis, wa_id, session)
        return

    if kind == "cxlno":
        await _clear_session(redis, wa_id)
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "cancel_kept"))
        return

    if kind == "spec":
        session["specialty_slug"] = value
        await _send_city_picker(db, redis, wa_id, session)
        return

    if kind == "city":
        session["city"] = value
        await _send_doctor_picker(db, redis, wa_id, session)
        return

    if kind == "doc":
        info = await _load_doctor(db, UUID(value))
        if info is None:
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "no_doctors"))
            await _clear_session(redis, wa_id)
            return
        session.update(info)  # doctor_id, doctor_name, specialty, city, hospital, fee
        # A doctor tapped straight from an Aria search list is a booking
        # entry point too — the identity gate must run before the first
        # booking step, resuming at the type picker once resolved.
        session["resume"] = "type"
        if not await _ensure_patient_selected(db, redis, wa_id, session):
            return
        await _send_type_picker(db, redis, wa_id, session)
        return

    if kind == "member":
        # Re-derive the roster server-side rather than trusting the tapped
        # row id — the same top-risk mitigation the identity disambiguation
        # flow applies (the id round-trips through a webhook payload).
        from app.services import booking_identity

        listed = session.get("members", {})
        phone = whatsapp_identity_service.to_mobile_format(wa_id)
        roster = await booking_identity.roster(phone, db)
        matched = next((p for p in roster if p["id"] == value), None)
        if value not in listed or matched is None:
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "member_expired"))
            return
        session["patient_id"] = matched["id"]
        session["patient_name"] = _display_name(matched["name"], session.get("contact_name"))
        await _resume_flow(db, redis, wa_id, session)
        return

    if kind == "regok":
        if await _do_register(db, redis, wa_id, session):
            await _resume_flow(db, redis, wa_id, session)
        return

    if kind == "regedit":
        # Start the details over from the name — both fields re-collected.
        session.pop("reg_name", None)
        session.pop("reg_dob", None)
        session["step"] = STEP_REG_NAME
        await _save_session(redis, wa_id, session)
        await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "reg_name_prompt"))
        return

    if kind == "type":
        session["appt_type"] = value if value in ("opd", "teleconsult") else "opd"
        if session["appt_type"] == "opd":
            await _send_opd_session_picker(db, redis, wa_id, session)  # token queue
        else:
            await _send_date_picker(db, redis, wa_id, session)         # tele slots
        return

    if kind == "opdsess":
        session["opd_session_id"] = value
        inter = message.interactive
        reply = (inter.list_reply or inter.button_reply) if inter is not None else None
        session["opd_session_label"] = reply.title if reply else "OPD session"
        await _send_confirm(db, redis, wa_id, session)
        return

    if kind == "date":
        session["date"] = value
        await _send_slot_picker(db, redis, wa_id, session)
        return

    if kind == "slot":
        slot_title = ""
        inter = message.interactive
        if inter is not None:
            reply = inter.list_reply or inter.button_reply
            slot_title = reply.title if reply else ""
        session["slot_id"] = value
        session["slot_label"] = slot_title or "selected time"
        await _send_confirm(db, redis, wa_id, session)
        return

    if kind == "confirm":
        has_target = session.get("slot_id") or session.get("opd_session_id")
        if not session.get("doctor_id") or not has_target:
            await _clear_session(redis, wa_id)
            await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "expired"))
            return
        if session.get("mode") == "reschedule":
            await _do_reschedule(db, redis, wa_id, session)
        else:
            await _do_book(db, redis, wa_id, session)
        return

    # Unknown ``bk:`` kind — treat as a stray nudge rather than crash.
    await whatsapp_service.send_text(db, wa_id, _t(session["lang"], "stray"))
