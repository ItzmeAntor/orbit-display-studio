// English lives next to the code as the fallback of t(key, "English"); other languages override by key.
// A language is listed only when it is complete, see docs/TRANSLATING.md.
export const LANGS = { en: "English", bn: "বাংলা" };

const T = {
  bn: {
    // home
    brightness: "উজ্জ্বলতা", detecting: "স্ক্রিন খোঁজা হচ্ছে…", cantRead: "উজ্জ্বলতা জানা যাচ্ছে না", laptop: "ল্যাপটপ", screen: "স্ক্রিন", laptopScreen: "ল্যাপটপের স্ক্রিন",
    noScreen: "কোনো স্ক্রিন নেই", noScreenHelp: "কোনো স্ক্রিন পাওয়া যায়নি। তার লাগানো আছে কি না দেখুন, তারপর উপরে ডানে নামে চাপ দিয়ে “আবার স্ক্রিন খুঁজুন” বাছুন।",
    chooseScreen: "স্ক্রিন বাছুন", screens: "স্ক্রিন", demoMode: "ডেমো", syncAll: "সবগুলোতে একই উজ্জ্বলতা", synced: "সব স্ক্রিন এখন {v}%-এ", redetect: "আবার স্ক্রিন খুঁজুন", found: "{n}টি স্ক্রিন পাওয়া গেছে",
    comfort: "চোখের আরাম", comfortCard: "উষ্ণ ও আরামদায়ক", picture: "ছবি", pictureCard: "রং ও আরও", gaming: "গেমিং", looks: "লুক", looksCount: "{n}টি লুক",
    help: "সাহায্য", settings: "সেটিংস", back: "পেছনে", close: "বন্ধ করুন",
    keepChanges: "এটা রাখবেন?", revertingSoon: "কিছু না করলে Orbit নিজেই আগের অবস্থায় ফিরে যাবে।", revert: "ফিরে যান", keep: "রাখুন", kept: "রাখা হয়েছে", reverted: "আগের অবস্থায় ফিরেছে", someFailed: "সব স্ক্রিন সাড়া দেয়নি। আবার চেষ্টা করুন।",
    // messages
    actionFailed: "কাজ হয়নি। আবার চেষ্টা করুন।", tryAgain: "আবার চেষ্টা করুন", offline: "Orbit সাড়া দিচ্ছে না। ঘড়ির পাশের আইকন থেকে Orbit বন্ধ করে আবার চালু করুন।", timedOut: "মনিটর অনেক দেরি করছে। আবার চেষ্টা করুন।",
    perfDown: "Orbit যেন মসৃণ চলে, তাই পেছনের ছবি এখন একটু সরল।", copied: "কপি হয়েছে", copyFailed: "কপি করা যায়নি। লেখাটি বেছে Ctrl+C চাপুন।", apiKeyPrompt: "এই Orbit-এর জন্য একটি কী দরকার:",
    saved: "সংরক্ষিত", save: "সংরক্ষণ", apply: "প্রয়োগ করুন", delete: "মুছুন", copy: "কপি", on: "চালু", off: "বন্ধ", more: "আরও", name: "নাম",
    defaultIs: "ডিফল্ট: {v}", bestIs: "সেরা: {v}", putBack: "ডিফল্টে ফেরান", allBack: "সব ডিফল্টে ফেরান", allBackDone: "ডিফল্টে ফিরেছে", defaultList: "ডিফল্ট তালিকা", listAsk: "আপনার তালিকা বদলে Orbit-এর নিজের তালিকা দেবেন?",
    // monitor controls
    notKnown: "অজানা", pickOne: "একটি বাছুন…", notReported: "এটা এখন কীসে আছে, আপনার মনিটর জানায় না। সেট করতে একটি বাছুন।",
    c_contrast: "কনট্রাস্ট", c_sharpness: "তীক্ষ্ণতা", c_picture_mode: "ছবির মোড", c_color_preset: "রঙের ধরন",
    c_dynamic_contrast: "অটো কনট্রাস্ট", c_dynamic_contrast_h: "দেখার সময় নিজে থেকেই উজ্জ্বলতা বদলায়। বেশির ভাগ মানুষের জন্য বন্ধ রাখাই ভালো।",
    c_overdrive: "নড়াচড়া আরও পরিষ্কার", c_overdrive_h: "দ্রুত নড়াচড়ায় ঝাপসা কমায়। বেশির ভাগ স্ক্রিনে “সাধারণ” সবচেয়ে ভালো। এর আরেক নাম Overdrive।",
    c_adaptive_sync: "মসৃণ গেমপ্লে", c_adaptive_sync_h: "গেমে ছবি ছিঁড়ে যাওয়া বন্ধ করে। এর আরেক নাম Adaptive-Sync বা FreeSync।",
    c_black_equalizer: "অন্ধকারে দেখা", c_black_equalizer_h: "গেমের অন্ধকার জায়গা উজ্জ্বল করে।", c_low_latency: "দ্রুত সাড়া", c_low_latency_h: "মাউস ও কিবোর্ডে স্ক্রিন আরও তাড়াতাড়ি সাড়া দেয়।",
    c_input: "ইনপুট", c_volume: "ভলিউম", c_mute: "শব্দ", c_osd_lock: "মনিটরের বোতাম", c_osd_lock_h: "লক করলে ভুল করে কেউ সেটিং বদলাতে পারবে না।", c_eco_mode: "বিদ্যুৎ সাশ্রয়",
    lvl_Off: "বন্ধ", lvl_On: "চালু", lvl_Normal: "সাধারণ", lvl_Fast: "দ্রুত", lvl_Extreme: "সর্বোচ্চ", lvl_Low: "কম", lvl_Medium: "মাঝারি", lvl_High: "বেশি", lvl_Max: "সর্বোচ্চ", lvl_Auto: "অটো",
    lvl_Unlocked: "খোলা", lvl_Locked: "লক", lvl_Standard: "সাধারণ", lvl_Eco: "সাশ্রয়ী", lvl_Performance: "শক্তিশালী",
    inputAsk: "মনিটরকে {name}-এ নেবেন? এই পিসির ছবি সেখান থেকে চলে যাবে। ফিরতে মনিটরের ইনপুট বোতাম চাপুন।",
    laptopHint: "এটা আপনার ল্যাপটপের নিজের স্ক্রিন। এই সেটিংগুলো অন্য মনিটরের জন্য।", noReachHint: "Orbit এই মনিটরের সেটিং ধরতে পারছে না। মনিটরের বোতাম দিয়ে মেনু খুলে DDC/CI চালু করুন, তারপর আবার চেষ্টা করুন।",
    nothingHere: "এই মনিটরে এখানে বদলানোর কিছু নেই।",
    // eye comfort and picture
    comfortLead: "স্ক্রিনকে উষ্ণ আর চোখের জন্য আরামদায়ক করে, বিশেষ করে রাতে।", comfortSub: "সন্ধ্যার জন্য উষ্ণ রং", blueLight: "নীল আলো কমান", warmth: "উষ্ণতা", normalColors: "স্বাভাবিক রঙে ফিরুন", colorsNormal: "রং আবার স্বাভাবিক",
    vibrance: "রঙের গাঢ়তা", vibranceNote: "বাড়ালে রং আরও গাঢ় হয়।", displayMode: "স্ক্রিনের মাপ ও মসৃণতা", displayModeSub: "রেজোলিউশন ও রিফ্রেশ রেট", hdrSub: "সিনেমা ও গেমে আরও ঝলমলে আলো",
    hdrNote: "HDR সিনেমা ও গেমের জন্য। সাধারণ অ্যাপ HDR ছাড়া বেশি ভালো দেখাতে পারে।", hdrFailed: "Windows এই স্ক্রিনের HDR বদলাতে পারেনি।", sdrBrightness: "সাধারণ অ্যাপের উজ্জ্বলতা",
    monitorPage: "ইনপুট, শব্দ ও পাওয়ার", monitorPageSub: "ইনপুট বদল, ভলিউম, স্ক্রিন বন্ধ, রিসেট",
    modesNA: "এটা বদলাতে সিস্টেমের ডিসপ্লে সেটিংস ব্যবহার করুন।", resolution: "রেজোলিউশন", current: "এখন", resolutionNote: "সবচেয়ে বড়টি সবচেয়ে স্পষ্ট।", refresh: "মসৃণতা", refreshNote: "সংখ্যা যত বেশি, নড়াচড়া তত মসৃণ।",
    modeFailed: "স্ক্রিন এটা নেয়নি। কিছুই বদলায়নি।", modeSafe: "ছবি চলে গেলে শুধু ১০ সেকেন্ড অপেক্ষা করুন। Orbit নিজেই ফিরে যাবে।", nowAt: "এখন",
    power: "পাওয়ার ও রিসেট", screenOff: "স্ক্রিন বন্ধ করুন", screenOffAsk: "এই স্ক্রিন বন্ধ করবেন? আবার জাগাতে মাউস নাড়ুন বা কোনো কী চাপুন।", resetPicture: "ছবি রিসেট", resetPictureAsk: "উজ্জ্বলতা, কনট্রাস্ট ও রং আবার স্বাভাবিক করবেন?",
    resetAll: "সব রিসেট", resetAllAsk: "মনিটরে সেভ করা সব সেটিং মুছবেন, তার নিজের মেনুর সেটিংসহ? এটা আর ফেরানো যাবে না।", resetFailed: "মনিটর রিসেট নেয়নি।", resetDone: "হয়ে গেছে। মনিটর স্বাভাবিক সেটিংয়ে ফিরেছে।",
    // crosshair
    crosshair: "ক্রসহেয়ার", crosshairSub: "সব সময় আপনার মূল স্ক্রিনের মাঝখানে", showCrosshair: "ক্রসহেয়ার দেখান", shape: "আকৃতি", cs_cross: "ক্রস", cs_dot: "বিন্দু", cs_circle: "বৃত্ত", cs_x: "X",
    color: "রং", size: "মাপ", thickness: "পুরুত্ব", gap: "মাঝের ফাঁকা জায়গা",
    // looks
    look: "লুক", looksLead: "ব্যবহার করতে একটিতে চাপ দিন।", look_smooth: "সবচেয়ে মসৃণ", look_smooth_h: "আপনার স্ক্রিন যতটা মসৃণ হতে পারে", look_game: "গেমিং", look_game_h: "দ্রুত ও পরিষ্কার", look_movie: "সিনেমা", look_movie_h: "নরম, স্বাভাবিক রং",
    look_read: "পড়া", look_read_h: "চোখের জন্য আরামদায়ক", look_true: "আসল রং", look_true_h: "ছবি ও ডিজাইনের জন্য", look_night: "রাত", look_night_h: "মৃদু ও উষ্ণ", look_own: "আপনার নিজের লুক",
    lookOn: "{name} চালু হয়েছে", lookFailed: "মনিটর সাড়া দেয়নি। আবার চেষ্টা করুন।", allScreens: "সব স্ক্রিনে ব্যবহার করুন", deleteAsk: "“{name}” মুছবেন?",
    saveCurrent: "এখনকার চেহারা সংরক্ষণ করুন", saveLead: "এই স্ক্রিনের উজ্জ্বলতা, রং ও গেমিং সেটিং রেখে দেয়, যেন এক চাপেই ফিরে আসতে পারেন।", lookNameHint: "যেমন: আমার সন্ধ্যা", nameNeeded: "আগে একটি নাম দিন।",
    nameTaken: "এই নাম আগেই ব্যবহার হয়েছে। অন্য নাম দিন।", replaceAsk: "“{name}” আগে থেকেই আছে। বদলে দেবেন?",
    // automatic
    automatic: "নিজে থেকেই", schedule: "দিন ও রাত", scheduleSub: "উজ্জ্বলতা ও উষ্ণতা নিজে থেকেই বদলায়", scheduleLead: "সন্ধ্যায় স্ক্রিন মৃদু ও উষ্ণ হয়, সকালে আবার উজ্জ্বল।", scheduleOn: "সময় অনুযায়ী বদলান",
    ph_day: "দিন", ph_evening: "সন্ধ্যা", ph_night: "রাত", startsAt: "শুরু",
    appRules: "গেম ও অ্যাপ", appRulesSub: "গেম খুললে নিজে থেকেই লুক বদলায়", appRulesLead: "এগুলোর কোনোটি খুললে Orbit আপনার বাছা লুক ব্যবহার করবে। বন্ধ করলে আপনার নিজের লুক ফিরে আসবে।", appRulesOn: "গেম ও অ্যাপে লুক বদলান",
    appName: "গেম বা অ্যাপ", addApp: "গেম বা অ্যাপ যোগ করুন", appNameHelp: "প্রোগ্রামের ফাইলের নাম লিখুন। নাম জানতে: গেম খুলে Ctrl + Shift + Esc চাপুন, গেমের উপর রাইট-ক্লিক করে “Go to details” বাছুন।",
    hotkeys: "কিবোর্ড শর্টকাট", hotkeysSub: "যেকোনো জায়গা থেকে উজ্জ্বলতা বা লুক বদলান", hotkeysOn: "শর্টকাট ব্যবহার করুন", hotkeysNA: "শর্টকাট শুধু Windows-এ কাজ করে।", hotkeysTaken: "এটা অন্য প্রোগ্রাম ব্যবহার করছে। অন্য একটি বাছুন:",
    act_up: "আরও উজ্জ্বল", act_down: "আরও মৃদু", act_cross: "ক্রসহেয়ার চালু বা বন্ধ", shortcut: "শর্টকাট", comboUnknown: "এই কী ব্যবহার করা যাবে না। অক্ষর, সংখ্যা বা তীর চিহ্নের কী চেষ্টা করুন।", comboHelp: "একটি ঘরে ক্লিক করে পছন্দের কী চাপুন।", comboNeedsCtrl: "Ctrl বা Alt-এর সঙ্গে আরেকটি কী চাপুন, যেমন Ctrl + Alt + G।",
    // brightness keys and popup
    brightnessKeys: "উজ্জ্বলতার কী ও পপআপ", brightnessKeysSub: "Fn কী, আর পপআপ দেখতে কেমন হবে", fnKeys: "Fn উজ্জ্বলতার কী মাউসের সঙ্গে চলবে", fnKeysNote: "মাউস যে স্ক্রিনে আছে, কী সেটিই বদলায়।",
    hideWinPopup: "Windows-এর উজ্জ্বলতার পপআপ লুকান", hideWinPopupNote: "শুধু Orbit-এর পপআপ দেখাবে। ভলিউমের পপআপ আগের মতোই থাকবে।", keyStep: "প্রতি চাপে কতটা বদলাবে",
    popupStyle: "পপআপের ধরন", popup_orbit: "Orbit", popup_windows: "Windows", popup_ring: "রিং", popup_vertical: "খাড়া", popup_blocks: "ব্লক", popup_number: "বড় সংখ্যা", popup_minimal: "ছোট", popup_edge: "কিনারার দাগ",
    small: "ছোট", medium: "মাঝারি", large: "বড়", moreOptions: "আরও অপশন", popupTheme: "পেছনের রং", dark: "গাঢ়", light: "হালকা", glass: "স্বচ্ছ",
    popupPosition: "জায়গা", auto: "অটো", bottom: "নিচে", top: "উপরে", left: "বামে", right: "ডানে", center: "মাঝখানে", nearMouse: "মাউসের কাছে", popupName: "স্ক্রিনের নাম দেখান", popupTry: "স্ক্রিনে দেখান", popupNoDesktop: "পপআপ শুধু Orbit অ্যাপে দেখা যায়।",
    autoColor: "অটো", orange: "কমলা", red: "লাল", purple: "বেগুনি", blue: "নীল", cyan: "আকাশি", green: "সবুজ", yellow: "হলুদ", white: "সাদা",
    // settings
    appearance: "চেহারা", language: "ভাষা", accent: "রং", effects: "চলমান ব্যাকগ্রাউন্ড", effectsNote: "এই উইন্ডোর জ্বলজ্বলে রিং ও বিন্দু", fx_auto: "অটো", fx_high: "সবচেয়ে সুন্দর", fx_low: "ব্যাটারি বাঁচায়", fx_off: "বন্ধ",
    fixes: "কিছু ঠিক না থাকলে", keepMode: "ঘুম থেকে জাগলেও আমার রেজোলিউশন রাখুন", keepModeNote: "Windows বদলে ফেললে আবার ঠিক করে দেয়", accel3d: "গ্রাফিক্স কার্ড ব্যবহার করুন", accel3dNote: "এই উইন্ডো ঝিলমিল করলে বা কালো থাকলে বন্ধ করুন",
    restartToApply: "এটা চালু করতে Orbit রিস্টার্ট করুন।", restartNow: "এখনই রিস্টার্ট", adminNeeded: "মনিটর নিয়ন্ত্রণ করতে Orbit-এর অনুমতি দরকার। Orbit বন্ধ করে আবার খুলুন, Windows জিজ্ঞেস করলে Yes চাপুন।",
    helpSub: "Orbit কীভাবে ব্যবহার করবেন", report: "সমস্যা জানান", reportSub: "যিনি সাহায্য করবেন তাঁর জন্য একটি ফাইল", reportLead: "কিছু কাজ করছে না? একটি রিপোর্ট ফাইল সংরক্ষণ করে যিনি সাহায্য করেন তাঁকে পাঠান। এতে কোনো পাসওয়ার্ড বা ব্যক্তিগত ফাইল নেই।",
    saveReport: "রিপোর্ট ফাইল সংরক্ষণ করুন", savedAt: "এখানে আছে:", recentProblems: "সাম্প্রতিক সমস্যা", noProblems: "কিছু নেই। সব ঠিক আছে।",
    // help
    tip_fn: "উজ্জ্বলতা বদলানো", tip_fn_h: "রিং বা দাগ টানুন, অথবা Fn উজ্জ্বলতার কী চাপুন। মাউস যে স্ক্রিনে আছে, কী সেটিই বদলায়।", tip_switch: "স্ক্রিন বাছা", tip_switch_h: "উপরে ডানে স্ক্রিনের নামে চাপ দিন।",
    tip_night: "রাতে চোখ ক্লান্ত?", tip_night_h: "চোখের আরাম চালু করুন, অথবা “দিন ও রাত”-কে নিজে থেকেই করতে দিন।", tip_tray: "Orbit কোথায় গেল?", tip_tray_h: "উইন্ডো বন্ধ করলেও Orbit ঘড়ির পাশে চলতে থাকে। পুরো বন্ধ করতে আইকনে রাইট-ক্লিক করুন।",
    tip_dark: "উজ্জ্বলতা বদলাচ্ছে না?", tip_dark_h: "মনিটরের বোতাম দিয়ে মেনু খুলে DDC/CI চালু করুন।", homepage: "ওয়েবসাইট ও আপডেট",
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
