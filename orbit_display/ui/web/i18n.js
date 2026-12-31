// English lives next to the code as the fallback of t(key, "English"); other languages override by key.
// A language is listed only when it is complete, see docs/TRANSLATING.md.
export const LANGS = { en: "English", bn: "English + বাংলা" };

// "বাংলা": names, buttons and choices stay English, the words everybody knows from Windows and games.
// Titles too. Only sentences that explain something are translated, in everyday Bangla. They call things by the English
// name that is on the screen. tests/test_ui_texts.py checks both.
const T = {
  bn: {
    // home
    cantRead: "Brightness জানা যাচ্ছে না",
    noScreenHelp: "কোনো screen পাওয়া যায়নি। তার ঠিকমতো লাগানো আছে কি না দেখুন। তারপর উপরে ডান দিকের নামে click করে “Find screens again” চাপুন।",
    synced: "সব screen এখন {v}%-এ আছে",
    revertingSoon: "কিছু না করলে একটু পরে নিজে থেকেই আগের মতো হয়ে যাবে।",
    reverted: "আবার আগের মতো হয়ে গেছে",
    // messages
    actionFailed: "কাজ হয়নি। আবার চেষ্টা করুন।",
    offline: "Orbit সাড়া দিচ্ছে না। ঘড়ির পাশের icon থেকে Orbit বন্ধ করে আবার চালু করুন।",
    timedOut: "Monitor সাড়া দিতে দেরি করছে। আবার চেষ্টা করুন।",
    someFailed: "সব screen সাড়া দেয়নি। আবার চেষ্টা করুন।",
    perfDown: "Orbit যেন আটকে না যায়, তাই background একটু হালকা করা হয়েছে।",
    copyFailed: "Copy হয়নি। লেখাটা select করে Ctrl+C চাপুন।",
    apiKeyPrompt: "এই Orbit চালাতে একটা key লাগবে:",
    listAsk: "আপনার list মুছে Orbit-এর নিজের list বসাবেন?",
    // monitor settings
    notReported: "এখন কোনটা চালু আছে, monitor তা জানায় না। যেকোনো একটা বেছে নিন।",
    c_dynamic_contrast_h: "ছবি দেখার সময় আলো নিজে থেকেই কমে-বাড়ে। বন্ধ রাখাই ভালো।",
    c_overdrive_h: "দ্রুত নড়াচড়ার সময় ঝাপসা ভাব কমায়। Normal রাখাই ভালো। আরেক নাম Overdrive।",
    c_adaptive_sync_h: "Game খেলার সময় ছবি কেটে যাওয়া বন্ধ করে। আরেক নাম Adaptive-Sync বা FreeSync।",
    c_black_equalizer_h: "Game-এর অন্ধকার জায়গা পরিষ্কার দেখা যায়।",
    c_low_latency_h: "Mouse ও keyboard চাপলে screen আরও তাড়াতাড়ি সাড়া দেয়।",
    c_osd_lock_h: "Lock করলে monitor-এর বোতামে ভুল করে চাপ লেগে কিছু বদলাবে না।",
    inputAsk: "Monitor-কে {name}-এ নেবেন? তখন এই PC-র ছবি আর দেখা যাবে না। ফিরে আসতে monitor-এর input বোতাম চাপুন।",
    laptopHint: "এটা laptop-এর নিজের screen। এই setting গুলো আলাদা monitor-এর জন্য।",
    noReachHint: "Orbit এই monitor-এর setting বদলাতে পারছে না। Monitor-এর বোতাম দিয়ে menu খুলে DDC/CI চালু করুন, তারপর আবার চেষ্টা করুন।",
    nothingHere: "এই monitor-এ এখানে বদলানোর মতো কিছু নেই।",
    // eye comfort, picture, screen
    comfortLead: "Screen-এর রং একটু হলদে করে, যাতে চোখে আরাম লাগে। রাতে বেশি কাজে দেয়।",
    colorsNormal: "রং আবার স্বাভাবিক হয়ে গেছে",
    vibranceNote: "বাড়ালে রং আরও গাঢ় দেখায়।",
    hdrSub: "Movie আর game-এ আলো আরও ঝলমলে",
    hdrNote: "HDR movie আর game-এর জন্য। অন্য সময় বন্ধ রাখলে ছবি বেশি ভালো লাগতে পারে।",
    hdrFailed: "Windows এই screen-এর HDR বদলাতে পারেনি।",
    monitorPageSub: "Input বদলানো, volume, screen বন্ধ, reset",
    modesNA: "এটা Windows-এর Display settings থেকে বদলান।",
    resolutionNote: "সবচেয়ে বড়টায় ছবি সবচেয়ে পরিষ্কার।",
    refreshNote: "সংখ্যা যত বেশি, নড়াচড়া তত মসৃণ।",
    modeFailed: "এই screen-এ এটা চলে না। কিছুই বদলায়নি।",
    modeSafe: "ছবি চলে গেলে ভয় নেই, ১০ সেকেন্ড অপেক্ষা করুন। নিজে থেকেই আগের মতো হয়ে যাবে।",
    screenOffAsk: "এই screen বন্ধ করবেন? আবার চালু করতে mouse নাড়ান বা যেকোনো key চাপুন।",
    resetPictureAsk: "Brightness, contrast আর রং আবার আগের default-এ নেবেন?",
    resetAllAsk: "Monitor-এর সব setting মুছে নতুনের মতো করবেন? এটা আর ফেরত আনা যাবে না।",
    resetFailed: "Monitor reset হয়নি। আবার চেষ্টা করুন।",
    resetDone: "হয়ে গেছে। Monitor আবার default-এ আছে।",
    crosshairSub: "সব সময় main screen-এর ঠিক মাঝখানে",
    // looks
    looksLead: "যেটা চান, সেটায় চাপুন।",
    lookFailed: "Monitor সাড়া দেয়নি। আবার চেষ্টা করুন।",
    deleteAsk: "“{name}” মুছে ফেলবেন?",
    saveLead: "এখন screen-এর brightness, রং আর gaming setting যেমন আছে, তেমন save হবে। পরে এক চাপেই ফিরে আসবে।",
    nameNeeded: "আগে একটা নাম দিন।",
    nameTaken: "এই নাম আগেই আছে। অন্য একটা নাম দিন।",
    replaceAsk: "“{name}” নামে একটা আগেই আছে। সেটা বদলে দেবেন?",
    // day and night, games, shortcuts
    scheduleSub: "আলো আর রং সময় দেখে নিজে থেকেই বদলায়",
    scheduleLead: "সন্ধ্যায় screen-এর আলো কমবে আর রং একটু হলদে হবে। সকালে আবার আগের মতো।",
    appRulesSub: "Game খুললে নিজে থেকেই look বদলায়",
    appRulesLead: "এই list-এর কোনো game বা app খুললে তার look চালু হবে। বন্ধ করলে আপনার নিজের look ফিরে আসবে।",
    appNameHelp: "Game-এর file-এর নাম লিখুন। নাম না জানলে: game খুলে Ctrl + Shift + Esc চাপুন, game-এর উপর right-click করে “Go to details” চাপুন।",
    hotkeysSub: "যেকোনো জায়গা থেকে brightness বা look বদলান",
    hotkeysNA: "Shortcut শুধু Windows-এ চলে।",
    hotkeysTaken: "এটা অন্য program ব্যবহার করছে। অন্য একটা দিন:",
    comboNeedsCtrl: "সাথে Ctrl বা Alt চাপতে হবে। যেমন Ctrl + Alt + G।",
    comboUnknown: "এই key দিয়ে হবে না। অক্ষর, সংখ্যা বা arrow key দিন।",
    comboHelp: "ঘরে click করুন, তারপর যে key চান সেটা চাপুন।",
    // brightness keys and popup
    brightnessKeysSub: "Fn key আর popup দেখতে কেমন হবে",
    fnKeysNote: "Mouse যে screen-এ থাকবে, Fn key চাপলে শুধু সেই screen-এর brightness বদলাবে।",
    hideWinPopupNote: "Brightness বদলালে শুধু Orbit-এর popup দেখাবে। Volume-এর popup আগের মতোই থাকবে।",
    popupNoDesktop: "Popup শুধু Orbit app-এ দেখা যায়।",
    // settings
    effectsNote: "এই window-র জ্বলজ্বলে রিং আর আলোর বিন্দু",
    keepModeNote: "PC ঘুম থেকে ওঠার পর Windows resolution বদলে দিলে Orbit আবার ঠিক করে দেবে",
    accel3dNote: "এই window কাঁপলে বা কালো হয়ে থাকলে এটা বন্ধ করুন",
    restartToApply: "চালু করতে Orbit restart করতে হবে।",
    adminNeeded: "Monitor বদলাতে Orbit-এর অনুমতি লাগবে। Orbit বন্ধ করে আবার খুলুন, Windows জিজ্ঞেস করলে Yes চাপুন।",
    helpSub: "Orbit কীভাবে চালাবেন",
    reportSub: "যে সাহায্য করবে, তার জন্য একটা file",
    reportLead: "কোনো সমস্যা হচ্ছে? এখান থেকে একটা report file save করে যে সাহায্য করবে তাকে পাঠান। এতে আপনার password বা নিজের কোনো file থাকে না।",
    noProblems: "কোনো সমস্যা নেই। সব ঠিক আছে।",
    // help
    tip_fn_h: "রিং বা নিচের দাগ mouse দিয়ে টানুন, অথবা Fn brightness key চাপুন। Mouse যে screen-এ আছে, শুধু সেটাই বদলাবে।",
    tip_switch_h: "উপরে ডান দিকে screen-এর নামে click করুন।",
    tip_night_h: "Eye comfort চালু করুন। অথবা Day and night চালু রাখুন, তাহলে নিজে থেকেই হবে।",
    tip_tray_h: "Window বন্ধ করলেও Orbit ঘড়ির পাশে চলতে থাকে। পুরো বন্ধ করতে সেখানে Orbit-এর icon-এ right-click করুন।",
    tip_dark_h: "Monitor-এর বোতাম দিয়ে menu খুলে DDC/CI চালু করুন।",
  },
};

let lang = "en";

export function setLang(code) {
  const base = String(code || "en").toLowerCase().split("-")[0];
  lang = LANGS[base] ? base : "en";
  document.documentElement.lang = lang;
}

export function currentLang() {
  return lang;
}

export function t(key, fallback) {
  return T[lang]?.[key] || fallback || key;
}

/** Texts written in index.html. */
export function applyStaticStrings() {
  for (const el of document.querySelectorAll("[data-i18n]")) {
    el.dataset.i18nEn ??= el.textContent;
    el.textContent = t(el.dataset.i18n, el.dataset.i18nEn);
  }
  for (const el of document.querySelectorAll("[data-i18n-aria]")) {
    el.dataset.i18nAriaEn ??= el.getAttribute("aria-label");
    const text = t(el.dataset.i18nAria, el.dataset.i18nAriaEn);
    el.setAttribute("aria-label", text);
    if (el.classList.contains("help-btn")) el.title = text;
  }
}
