// English source labels are also the fallback when a translation is missing.
const hindi = {
  "Language": "भाषा",
  "Page actions": "पेज के विकल्प",
  "Clinic reception": "क्लिनिक स्वागत कक्ष",
  "Staff sign-in": "कर्मचारी लॉगिन",
  "Sign in to manage the waiting list and counters.": "प्रतीक्षा सूची और काउंटर सँभालने के लिए लॉगिन करें।",
  "Incorrect username or password.": "यूज़रनेम या पासवर्ड गलत है।",
  "Username": "यूज़रनेम",
  "Password": "पासवर्ड",
  "Sign in": "लॉगिन करें",
  "Sign out": "लॉगआउट करें",
  "Room display": "प्रतीक्षालय का डिस्प्ले",
  "Reception desk": "स्वागत कक्ष",
  "Issue tickets and call visitors in order of arrival.": "टिकट जारी करें और लोगों को आने के क्रम में बुलाएँ।",
  "Refresh": "अपडेट करें",
  "Issue ticket": "टिकट जारी करें",
  "Waiting list": "प्रतीक्षा सूची",
  "Next": "अगला",
  "No one is waiting": "कोई प्रतीक्षा नहीं कर रहा है",
  "Issue a ticket to add a visitor to the list.": "किसी को सूची में जोड़ने के लिए टिकट जारी करें।",
  "Service counters": "सेवा काउंटर",
  "Counter": "काउंटर",
  "Busy": "व्यस्त",
  "Available": "खाली",
  "Ticket": "टिकट",
  "Called": "बुलाया गया",
  "No active ticket": "कोई सक्रिय टिकट नहीं है",
  "Close ticket": "टिकट बंद करें",
  "Call next": "अगले को बुलाएँ",
  "Close": "बंद करें",
  "Watch the room display for your number.": "अपना नंबर देखने के लिए प्रतीक्षालय के डिस्प्ले पर नज़र रखें।",
  "Scan to open this ticket": "यह टिकट खोलने के लिए स्कैन करें",
  "Private ticket link": "टिकट का निजी लिंक",
  "Copy": "कॉपी करें",
  "Share only with this visitor. Valid for 24 hours.": "केवल इसी व्यक्ति से साझा करें। लिंक 24 घंटे तक मान्य है।",
  "Link copied. Share only with this visitor.": "लिंक कॉपी हो गया। केवल इसी व्यक्ति से साझा करें।",
  "Link selected. Use your device’s Copy command.": "लिंक चयनित है। डिवाइस पर कॉपी विकल्प चुनें।",
  "Print ticket": "टिकट प्रिंट करें",
  "Done": "पूरा हुआ",
  "Now calling": "अभी बुलाए गए नंबर",
  "No active calls": "अभी किसी को नहीं बुलाया गया है",
  "Please take a seat and keep your ticket with you.": "कृपया बैठें और अपना टिकट अपने पास रखें।",
  "Enable sound": "आवाज़ चालू करें",
  "Mute sound": "आवाज़ बंद करें",
  "New calls will be spoken aloud.": "नए नंबरों की घोषणा की जाएगी।",
  "Sound unavailable. Please follow the display.": "आवाज़ उपलब्ध नहीं है। कृपया डिस्प्ले देखें।",
  "Your ticket": "आपका टिकट",
  "Checking ticket…": "टिकट की जाँच हो रही है…",
  "Ticket unavailable": "टिकट उपलब्ध नहीं है",
  "This link is invalid or expired. Please ask reception for help.": "यह लिंक गलत है या इसकी अवधि समाप्त हो गई है। कृपया स्वागत कक्ष में संपर्क करें।",
  "Waiting": "प्रतीक्षा में",
  "Please take a seat. This page updates automatically.": "कृपया बैठें। यह पेज अपने आप अपडेट होगा।",
  "Go to Counter {counter}": "काउंटर {counter} पर जाएँ",
  "It’s your turn. Please have your ticket ready.": "आपकी बारी है। कृपया अपना टिकट तैयार रखें।",
  "Closed": "बंद",
  "Your visit at the counter is complete.": "काउंटर पर आपका काम पूरा हो गया है।",
  "Refresh status": "स्थिति अपडेट करें",
  "Live": "लाइव",
  "Connecting…": "कनेक्ट हो रहा है…",
  "Updates interrupted. Information may be out of date. Retrying automatically.": "अपडेट रुक गए हैं। जानकारी पुरानी हो सकती है। दोबारा कनेक्ट करने की कोशिश जारी है।",
  "Updates restored.": "अपडेट फिर से शुरू हो गए हैं।",
  "Could not confirm the action. Check the queue before trying again.": "कार्रवाई की पुष्टि नहीं हुई। फिर से कोशिश करने से पहले सूची देखें।",
  "No tickets are waiting.": "कोई टिकट प्रतीक्षा में नहीं है।",
  "Counter {counter} is already busy.": "काउंटर {counter} पहले से व्यस्त है।",
  "Only a ticket currently at a counter can be closed.": "केवल काउंटर पर सक्रिय टिकट बंद किया जा सकता है।",
  "Session changed. Reload this page to continue.": "सत्र बदल गया है। जारी रखने के लिए पेज फिर से खोलें।",
};

const picker = document.querySelector("#language");
const scope = location.pathname === "/login" ? "/staff" : location.pathname;
const preference = "your-turn-language:" + scope;
const title = document.title.split(" · ")[0];

export function t(key, values = {}) {
  const text = picker.value === "hi" ? hindi[key] ?? key : key;
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

export function translate(root) {
  for (const element of root.querySelectorAll("[data-t]")) {
    element.dataset.t ||= element.textContent;
    element.textContent = t(element.dataset.t);
  }
  for (const element of root.querySelectorAll("[aria-label], [alt]:not([alt=''])")) {
    const attr = element.hasAttribute("alt") ? "alt" : "aria-label";
    element.dataset.label ||= element.getAttribute(attr);
    element.setAttribute(attr, t(element.dataset.label));
  }
}

export function setupLanguage() {
  try {
    picker.value = localStorage.getItem(preference) === "hi" ? "hi" : "en";
  } catch {
    // Session-only selection still works when storage is blocked.
  }
  function apply() {
    document.documentElement.lang = picker.value;
    document.title = t(title) + " · Your Turn";
    translate(document);
    document.dispatchEvent(new Event("languagechange"));
  }
  apply();
  picker.addEventListener("change", () => {
    apply();
    try {
      localStorage.setItem(preference, picker.value);
    } catch {
      // The page remains usable without remembering a preference.
    }
  });
}
