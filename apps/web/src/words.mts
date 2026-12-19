const words = {
  session: ["Staff session", "कर्मचारी सत्र"],
  enter: ["Open shift", "शिफ़्ट खोलें"],
  leave: ["Sign out", "साइन आउट"],
  desk: ["Shelter desk", "आश्रय डेस्क"],
  dispatch: ["Dispatch", "प्रेषण"],
  relay: ["Rescue phone", "बचाव फ़ोन"],
  control: ["Control room", "नियंत्रण कक्ष"],
  role: ["Choose your role", "अपनी भूमिका चुनें"],
  working: ["Checking…", "जाँच जारी है…"],
  team: ["Team", "टीम"],
  claim: ["Request rescue place", "बचाव स्थान माँगें"],
  pass: ["Show at the desk", "डेस्क पर दिखाएँ"],
  load: ["Get team pass", "टीम पास लें"],
  again: ["Retry same request", "उसी अनुरोध को फिर भेजें"],
  lost: [
    "Response unknown. Retry the same request.",
    "उत्तर नहीं मिला। उसी अनुरोध को फिर भेजें।",
  ],
  taken: [
    "Already assigned. Call control for another option.",
    "पहले ही आवंटित है। दूसरे विकल्प के लिए नियंत्रण कक्ष को फ़ोन करें।",
  ],
  signing: [
    "Reserved. Signature pending. Retry before travel.",
    "आरक्षित। हस्ताक्षर बाकी हैं। यात्रा से पहले फिर प्रयास करें।",
  ],
  denied: [
    "Session expired or not allowed. Sign in again.",
    "सत्र समाप्त या अनुमति नहीं है। फिर साइन इन करें।",
  ],
  missing: [
    "No pass available for this team. Contact control.",
    "इस टीम का पास नहीं मिला। नियंत्रण कक्ष से संपर्क करें।",
  ],
  camera: ["Start camera", "कैमरा चालू करें"],
  photo: ["Choose image", "फ़ोटो चुनें"],
  capture: ["Read frame", "कोड पढ़ें"],
  cancel: ["Cancel", "रद्द करें"],
  blocked: [
    "Camera unavailable. Choose a photo instead.",
    "कैमरा उपलब्ध नहीं है। फ़ोटो चुनें।",
  ],
  unreadable: [
    "Frame one complete code. Ask staff for help if needed.",
    "एक पूरा कोड दिखाएँ। ज़रूरत हो तो कर्मचारी की मदद लें।",
  ],
  paste: ["Paste code", "कोड पेस्ट करें"],
  check: ["Check code", "कोड जाँचें"],
  invalid: [
    "Receipt does not match this pass. Check with the desk.",
    "रसीद पास से मेल नहीं खाती। डेस्क से जाँच कराएँ।",
  ],
  send: ["Send receipt", "रसीद भेजें"],
  scan: ["Scan desk receipt", "डेस्क की रसीद स्कैन करें"],
  uncertain: [
    "Delivery unknown. Retry or rescan the original receipt.",
    "पुष्टि नहीं मिली। फिर भेजें या मूल रसीद स्कैन करें।",
  ],
  confirmed: ["Cloud confirmed arrival", "क्लाउड में आगमन की पुष्टि हुई"],
  passOnly: [
    "A pass alone does not confirm arrival.",
    "केवल पास से आगमन की पुष्टि नहीं होती।",
  ],
  available: ["No W1 visit recorded here", "यहाँ W1 की प्रविष्टि नहीं हुई है"],
  walk: ["Record walk-in", "सीधे आए व्यक्ति की प्रविष्टि करें"],
  ask: ["Confirm a walk-in at W1?", "W1 पर प्रविष्टि की पुष्टि करें?"],
  occupied: [
    "W1 already recorded. Contact control if needed.",
    "W1 की प्रविष्टि हो चुकी है। ज़रूरत पर नियंत्रण कक्ष से संपर्क करें।",
  ],
  local: ["Local desk ready", "स्थानीय डेस्क तैयार है"],
  wan: ["Last cloud contact", "क्लाउड से पिछला संपर्क"],
  pending: [
    "Recorded locally · Delivery pending",
    "स्थानीय प्रविष्टि हुई · भेजना बाकी है",
  ],
  review: [
    "Cannot verify. Assist the person and check with dispatch.",
    "जाँच नहीं हो सकी। व्यक्ति की मदद करें और प्रेषण दल से जाँच कराएँ।",
  ],
  conflict: [
    "Records differ. Assist separately and contact control.",
    "रिकॉर्ड अलग हैं। सहायता जारी रखें और नियंत्रण कक्ष से बात करें।",
  ],
  preview: [
    "Preview only · No visit recorded yet",
    "केवल पूर्वावलोकन · प्रविष्टि अभी नहीं हुई",
  ],
  confirm: ["Confirm arrival", "आगमन की पुष्टि करें"],
  duplicate: ["Already recorded", "प्रविष्टि हो चुकी है"],
  recover: ["Show original receipt", "मूल रसीद दिखाएँ"],
  hide: ["Hide receipt", "रसीद छिपाएँ"],
  retry: ["Retry delivery", "फिर भेजें"],
  rescue: ["Scan rescue pass", "बचाव पास स्कैन करें"],
  wait: [
    "Relay pending · Service unavailable. Retry scheduled.",
    "भेजना बाकी है · सेवा उपलब्ध नहीं। फिर प्रयास होगा।",
  ],
  auth: [
    "Delivery pending. Renew desk delivery session.",
    "भेजना बाकी है। डेस्क का सत्र फिर शुरू करें।",
  ],
  bad: [
    "Delivery pending. Contact control to review the receipt.",
    "भेजना बाकी है। रसीद की जाँच के लिए नियंत्रण कक्ष से बात करें।",
  ],
  sync: ["Desk reconciliation pending", "डेस्क का मिलान बाकी है"],
  throttle: [
    "Waiting to retry · Rate limited",
    "अनुरोध सीमा लगी है · फिर प्रयास होगा",
  ],
  localError: [
    "Desk result unknown. Check the local record before retrying.",
    "स्थिति अज्ञात है। फिर प्रयास करने से पहले स्थानीय रिकॉर्ड जाँचें।",
  ],
  timeline: ["Handoffs", "हस्तांतरण"],
  requested: ["Requested", "अनुरोध"],
  issued: ["Pass issued", "पास जारी"],
  arrival: ["Verified return", "सत्यापित रसीद"],
  awaiting: ["Awaiting receipt", "रसीद की प्रतीक्षा"],
  unknown: ["Unknown", "अज्ञात"],
  refresh: ["Last refresh", "पिछली बार अद्यतन"],
  stale: [
    "Update unavailable · Showing previous information",
    "अद्यतन नहीं हुआ · पिछली जानकारी दिखाई जा रही है",
  ],
  contact: ["Desk heartbeat", "डेस्क का पिछला संकेत"],
  call: ["Call control", "नियंत्रण कक्ष को फ़ोन करें"],
  remind: ["Review after (minutes)", "समीक्षा का समय (मिनट)"],
  due: [
    "Check with the team. Keep the place held.",
    "टीम से पूछें। स्थान आरक्षित रखें।",
  ],
  empty: ["No requests recorded", "कोई अनुरोध दर्ज नहीं है"],
  phone: ["Control phone", "नियंत्रण कक्ष का फ़ोन"],
  reference: ["Reference", "संदर्भ"],
  recheck: ["Refresh", "ताज़ा करें"],
  deskStale: ["Desk contact is stale", "डेस्क का संपर्क पुराना है"],
};
export type Key = keyof typeof words;
export function translate(key: Key, hi: boolean) {
  if (!Object.hasOwn(words, key)) return key;
  const labels = words[key];
  return labels[hi ? 1 : 0] ?? labels[0] ?? key;
}
