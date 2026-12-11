/* Scheme Saathi front end: no framework, no inline script (strict CSP). */
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var SVG_NS = "http://www.w3.org/2000/svg";

  var state = {
    file: null,
    resizePromise: null,
    sessionId: null,
    report: null,
    extraction: null,
    acknowledged: new Set(),
    acknowledging: false,
    recorder: null,
    chunks: [],
    busy: false,
    speaking: false,
    activeUtterance: null
  };

  var SPEECH_LANG = {
    en: "en-IN", hi: "hi-IN", ta: "ta-IN", bn: "bn-IN",
    mr: "mr-IN", te: "te-IN", kn: "kn-IN", gu: "gu-IN"
  };

  var LANG_LABELS = {
    en: "English", hi: "हिन्दी", ta: "தமிழ்", bn: "বাংলা",
    mr: "मराठी", te: "తెలుగు", kn: "ಕನ್ನಡ", gu: "ગુજરાતી"
  };

  var I18N = {
    en: {
      tagline: "Messy notice in, checked checklist out",
      langLabel: "Language",
      contrastBtn: "High contrast",
      step1Title: "1. Give me what you have",
      step1Hint: "A photo of a notice, a voice note, or a forwarded message. Nothing is stored on the server.",
      tabPhoto: "Photo", tabVoice: "Voice", tabText: "Paste text",
      dropTitle: "Take a photo or choose a file",
      dropSub: "Drag & drop or tap · JPEG, PNG, WebP, HEIC or PDF (photos resized automatically)",
      recordBtn: "Start recording",
      voiceUploadLabel: "Or upload a voice note",
      textLabel: "Paste the message",
      analyseBtn: "Check this scheme",
      resetBtn: "Clear",
      step2Title: "2. What I read, and what I could check",
      speakBtn: "Read aloud",
      stopSpeakBtn: "Stop",
      printBtn: "Print checklist",
      checklistHeading: "Checklist",
      confirmTitle: "3. Confirm these yourself",
      confirmHint: "These items could not be matched to your input. Check the specific detail against the original notice or an official source before you act.",
      confirmDisclosure: "Tick only after you personally confirm the detail. This records your confirmation; it does not mean Scheme Saathi independently verified it.",
      mockNotice: "Offline demo: results are simulated for testing and are not live verification from a government department.",
      nextTitle: "Next steps",
      sourceSummary: "Show the text I read from your input",
      privacyLink: "Privacy Policy",
      badges: { verified: 'Matched to notice', unsupported: "Not in your input", contradicted: "Contradicted", rule_failed: "Needs a check" }
    },
    hi: {
      tagline: "सूचना की फोटो या संदेश से जाँची हुई सूची",
      langLabel: "भाषा",
      contrastBtn: "उच्च कंट्रास्ट",
      step1Title: "1. अपनी जानकारी दें",
      step1Hint: "सूचना की फोटो, आवाज़ संदेश, या फॉरवर्ड संदेश दें। सर्वर पर कुछ भी सेव नहीं होता।",
      tabPhoto: "फोटो", tabVoice: "आवाज़", tabText: "टेक्स्ट चिपकाएँ",
      dropTitle: "फोटो खींचें या फ़ाइल चुनें",
      dropSub: "JPEG, PNG, WebP, HEIC या PDF · फोटो अपने आप छोटा होगा",
      recordBtn: "रिकॉर्डिंग शुरू करें",
      voiceUploadLabel: "या आवाज़ फ़ाइल अपलोड करें",
      textLabel: "संदेश यहाँ चिपकाएँ",
      analyseBtn: "योजना जाँचें",
      resetBtn: "साफ़ करें",
      step2Title: "2. जो पढ़ा गया और जो जाँचा जा सका",
      speakBtn: "बोलकर सुनाएँ",
      stopSpeakBtn: "रोकें",
      printBtn: "सूची प्रिंट करें",
      checklistHeading: "दस्तावेज़ व शर्तें",
      confirmTitle: "3. इन्हें स्वयं जाँचें",
      confirmHint: "ये बातें आपके इनपुट से मेल नहीं खाईं। मूल सूचना या दफ़्तर से पुष्टि के बाद ही टिक करें।",
      nextTitle: "अगले कदम",
      sourceSummary: "इनपुट से पढ़ा गया पूरा पाठ देखें",
      privacyLink: "गोपनीयता नीति",
      badges: { verified: 'जाँचा गया', unsupported: "इनपुट में नहीं मिला", contradicted: "विरोधाभासी", rule_failed: "जाँच ज़रूरी" }
    },
    ta: {
      tagline: "அறிவிப்பு படம் அல்லது செய்தியிலிருந்து சரிபார்க்கப்பட்ட பட்டியல்",
      langLabel: "மொழி",
      contrastBtn: "உயர் மாறுபாடு",
      step1Title: "1. உங்களிடம் உள்ளதை கொடுங்கள்",
      step1Hint: "அறிவிப்பு படம், குரல் பதிவு அல்லது செய்தி. சர்வரில் எதுவும் சேமிக்கப்படாது.",
      tabPhoto: "படம்", tabVoice: "குரல்", tabText: "உரை ஒட்டுக",
      dropTitle: "படம் எடுக்கவும் அல்லது கோப்பை தேர்வு செய்யவும்",
      dropSub: "JPEG, PNG, WebP, HEIC அல்லது PDF",
      recordBtn: "பதிவு தொடங்கு",
      voiceUploadLabel: "அல்லது குரல் கோப்பை பதிவேற்றவும்",
      textLabel: "செய்தியை இங்கே ஒட்டவும்",
      analyseBtn: "திட்டத்தை சரிபார்",
      resetBtn: "அழி",
      step2Title: "2. படித்ததும் சரிபார்த்ததும்",
      speakBtn: "சத்தமாக படி",
      stopSpeakBtn: "நிறுத்து",
      printBtn: "பட்டியலை அச்சிடு",
      checklistHeading: "சரிபார்ப்பு பட்டியல்",
      confirmTitle: "3. நீங்களே உறுதிப்படுத்தவும்",
      confirmHint: "இவை உங்கள் உள்ளீட்டில் உறுதிப்படுத்தப்படவில்லை. அசல் அறிவிப்பைப் பார்த்த பிறகே டிக் செய்யவும்.",
      nextTitle: "அடுத்த படிகள்",
      sourceSummary: "படித்த உரையைக் காட்டு",
      privacyLink: "தனியுரிமைக் கொள்கை",
      badges: { verified: 'சரிபார்க்கப்பட்டது', unsupported: "உள்ளீட்டில் இல்லை", contradicted: "முரண்பாடு", rule_failed: "சரிபார்ப்பு தேவை" }
    },
    bn: {
      tagline: "নোটিশের ছবি বা বার্তা থেকে যাচাইকৃত তালিকা",
      langLabel: "ভাষা",
      contrastBtn: "উচ্চ বৈপরীত্য",
      step1Title: "1. আপনার তথ্য দিন",
      step1Hint: "নোটিশের ছবি, ভয়েস নোট বা বার্তা দিন। সার্ভারে কিছু সংরক্ষণ হয় না।",
      tabPhoto: "ছবি", tabVoice: "ভয়েস", tabText: "টেক্সট দিন",
      dropTitle: "ছবি তুলুন বা ফাইল বাছুন",
      dropSub: "JPEG, PNG, WebP, HEIC বা PDF",
      recordBtn: "রেকর্ডিং শুরু করুন",
      voiceUploadLabel: "অথবা ভয়েস ফাইল আপলোড করুন",
      textLabel: "বার্তা এখানে দিন",
      analyseBtn: "প্রকল্প যাচাই করুন",
      resetBtn: "পরিষ্কার করুন",
      step2Title: "2. যা পড়া হয়েছে ও যাচাই হয়েছে",
      speakBtn: "পড়ে শোনান",
      stopSpeakBtn: "থামুন",
      printBtn: "তালিকা প্রিন্ট করুন",
      checklistHeading: "যাচাই তালিকা",
      confirmTitle: "3. নিজে যাচাই করুন",
      confirmHint: "এই বিষয়গুলো ইনপুটে মেলেনি। মূল নোটিশ বা অফিস থেকে নিশ্চিত হয়ে তবেই টিক দিন।",
      nextTitle: "পরবর্তী ধাপ",
      sourceSummary: "ইনপুট থেকে পড়া লেখা দেখুন",
      privacyLink: "গোপনীয়তা নীতি",
      badges: { verified: 'যাচাইকৃত', unsupported: "ইনপুটে নেই", contradicted: "অসঙ্গতিপূর্ণ", rule_failed: "যাচাই প্রয়োজন" }
    },
    mr: {
      tagline: "सूचनेच्या फोटो किंवा संदेशातून तपासलेली यादी",
      langLabel: "भाषा",
      contrastBtn: "उच्च कॉन्ट्रास्ट",
      step1Title: "1. तुमच्याकडील माहिती द्या",
      step1Hint: "सूचनेचा फोटो, व्हॉइस नोट किंवा संदेश द्या. सर्व्हरवर काहीही साठवले जात नाही.",
      tabPhoto: "फोटो", tabVoice: "आवाज", tabText: "मजकूर पेस्ट करा",
      dropTitle: "फोटो काढा किंवा फाइल निवडा",
      dropSub: "JPEG, PNG, WebP, HEIC किंवा PDF",
      recordBtn: "रेकॉर्डिंग सुरू करा",
      voiceUploadLabel: "किंवा आवाज फाइल अपलोड करा",
      textLabel: "संदेश येथे पेस्ट करा",
      analyseBtn: "योजना तपासा",
      resetBtn: "पुसा",
      step2Title: "2. वाचलेला व तपासलेला तपशील",
      speakBtn: "वाचून दाखवा",
      stopSpeakBtn: "थांबवा",
      printBtn: "यादी प्रिंट करा",
      checklistHeading: "तपासणी यादी",
      confirmTitle: "3. हे स्वतः तपासा",
      confirmHint: "या बाबी मूळ इनपुटमध्ये जुळल्या नाहीत. मूळ सूचना किंवा कार्यालयातून खात्री झाल्यावरच टिक करा.",
      nextTitle: "पुढील पावले",
      sourceSummary: "इनपुटमधून वाचलेला मजकूर पहा",
      privacyLink: "गोपनीयता धोरण",
      badges: { verified: 'तपासलेले', unsupported: "इनपुटमध्ये नाही", contradicted: "विसंगत", rule_failed: "तपासणी आवश्यक" }
    },
    te: {
      tagline: "నోటీసు ఫోటో లేదా సందేశం నుండి సరిచూసిన జాబితా",
      langLabel: "భాష",
      contrastBtn: "అధిక కాంట్రాస్ట్",
      step1Title: "1. మీ వద్ద ఉన్నది ఇవ్వండి",
      step1Hint: "నోటీసు ఫోటో, వాయిస్ నోట్ లేదా సందేశం. సర్వర్‌లో ఏదీ సేవ్ చేయబడదు.",
      tabPhoto: "ఫోటో", tabVoice: "వాయిస్", tabText: "టెక్స్ట్ అతికించండి",
      dropTitle: "ఫోటో తీయండి లేదా ఫైల్ ఎంచుకోండి",
      dropSub: "JPEG, PNG, WebP, HEIC లేదా PDF",
      recordBtn: "రికార్డింగ్ ప్రారంభించండి",
      voiceUploadLabel: "లేదా వాయిస్ ఫైల్ అప్‌లోడ్ చేయండి",
      textLabel: "సందేశాన్ని ఇక్కడ అతికించండి",
      analyseBtn: "పథకాన్ని తనిఖీ చేయండి",
      resetBtn: "శుభ్రం చేయి",
      step2Title: "2. చదివినది మరియు సరిచూసినది",
      speakBtn: "చదివి వినిపించు",
      stopSpeakBtn: "ఆపు",
      printBtn: "జాబితాను ప్రింట్ చేయి",
      checklistHeading: "తనిఖీ జాబితా",
      confirmTitle: "3. మీరే నిర్ధారించండి",
      confirmHint: "ఇవి మీ ఇన్‌పుట్‌తో సరిపోలలేదు. అసలు నోటీసులో చూసిన తర్వాతే టిక్ చేయండి.",
      nextTitle: "తదుపరి దశలు",
      sourceSummary: "ఇన్‌పుట్ నుండి చదివిన పాఠాన్ని చూపు",
      privacyLink: "గోప్యతా విధానం",
      badges: { verified: 'సరిచూసినది', unsupported: "ఇన్‌పుట్‌లో లేదు", contradicted: "విరుద్ధం", rule_failed: "తనిఖీ అవసరం" }
    },
    kn: {
      tagline: "ಸೂಚನೆಯ ಫೋಟೋ ಅಥವಾ ಸಂದೇಶದಿಂದ ಪರಿಶೀಲಿಸಿದ ಪಟ್ಟಿ",
      langLabel: "ಭಾಷೆ",
      contrastBtn: "ಹೆಚ್ಚಿನ ಕಾಂಟ್ರಾಸ್ಟ್",
      step1Title: "1. ನಿಮ್ಮ ಬಳಿ ಇರುವುದನ್ನು ನೀಡಿ",
      step1Hint: "ಸೂಚನೆಯ ಫೋಟೋ, ಧ್ವನಿ ಸಂದೇಶ ಅಥವಾ ಪಠ್ಯ. ಸರ್ವರ್‌ನಲ್ಲಿ ಏನನ್ನೂ ಸಂಗ್ರಹಿಸಲಾಗುವುದಿಲ್ಲ.",
      tabPhoto: "ಫೋಟೋ", tabVoice: "ಧ್ವನಿ", tabText: "ಪಠ್ಯ ಅಂಟಿಸಿ",
      dropTitle: "ಫೋಟೋ ತೆಗೆಯಿರಿ ಅಥವಾ ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ",
      dropSub: "JPEG, PNG, WebP, HEIC ಅಥವಾ PDF",
      recordBtn: "ರೆಕಾರ್ಡಿಂಗ್ ಪ್ರಾರಂಭಿಸಿ",
      voiceUploadLabel: "ಅಥವಾ ಧ್ವನಿ ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ",
      textLabel: "ಸಂದೇಶವನ್ನು ಇಲ್ಲಿ ಅಂಟಿಸಿ",
      analyseBtn: "ಯೋಜನೆ ಪರಿಶೀಲಿಸಿ",
      resetBtn: "ತೆರವುಗೊಳಿಸಿ",
      step2Title: "2. ಓದಿದ್ದು ಮತ್ತು ಪರಿಶೀಲಿಸಿದ್ದು",
      speakBtn: "ಓದಿ ಹೇಳು",
      stopSpeakBtn: "ನಿಲ್ಲಿಸಿ",
      printBtn: "ಪಟ್ಟಿ ಮುದ್ರಿಸಿ",
      checklistHeading: "ಪರಿಶೀಲನಾ ಪಟ್ಟಿ",
      confirmTitle: "3. ನೀವೇ ದೃಢೀಕರಿಸಿ",
      confirmHint: "ಇವು ನಿಮ್ಮ ಇನ್‌ಪುಟ್‌ನಲ್ಲಿ ದೃಢಪಟ್ಟಿಲ್ಲ. ಮೂಲ ಸೂಚನೆ ನೋಡಿದ ನಂತರವೇ ಟಿಕ್ ಮಾಡಿ.",
      nextTitle: "ಮುಂದಿನ ಹಂತಗಳು",
      sourceSummary: "ಇನ್‌ಪುಟ್‌ನಿಂದ ಓದಿದ ಪಠ್ಯ ತೋರಿಸಿ",
      privacyLink: "ಗೌಪ್ಯತಾ ನೀತಿ",
      badges: { verified: 'ಪರಿಶೀಲಿತ', unsupported: "ಇನ್‌ಪುಟ್‌ನಲ್ಲಿ ಇಲ್ಲ", contradicted: "ವಿರುದ್ಧವಾಗಿದೆ", rule_failed: "ಪರಿಶೀಲನೆ ಅಗತ್ಯ" }
    },
    gu: {
      tagline: "નોટિસના ફોટા કે સંદેશામાંથી ચકાસેલી યાદી",
      langLabel: "ભાષા",
      contrastBtn: "ઉચ્ચ કોન્ટ્રાસ્ટ",
      step1Title: "1. તમારી પાસે જે છે તે આપો",
      step1Hint: "નોટિસનો ફોટો, અવાજ નોટ અથવા સંદેશો. સર્વર પર કશું સંગ્રહાતું નથી.",
      tabPhoto: "ફોટો", tabVoice: "અવાજ", tabText: "લખાણ પેસ્ટ કરો",
      dropTitle: "ફોટો લો અથવા ફાઇલ પસંદ કરો",
      dropSub: "JPEG, PNG, WebP, HEIC અથવા PDF",
      recordBtn: "રેકોર્ડિંગ શરૂ કરો",
      voiceUploadLabel: "અથવા અવાજની ફાઇલ અપલોડ કરો",
      textLabel: "સંદેશ અહીં પેસ્ટ કરો",
      analyseBtn: "યોજના તપાસો",
      resetBtn: "સાફ કરો",
      step2Title: "2. શું વાંચ્યું અને શું તપાસ્યું",
      speakBtn: "વાંચી સંભળાવો",
      stopSpeakBtn: "બંધ કરો",
      printBtn: "યાદી પ્રિન્ટ કરો",
      checklistHeading: "તપાસ યાદી",
      confirmTitle: "3. જાતે ખાતરી કરો",
      confirmHint: "આ બાબતો તમારા ઇનપુટમાં મળી નથી. મૂળ નોટિસ કે કચેરીથી ખાતરી કરીને જ ટિક કરો.",
      nextTitle: "આગળના પગલાં",
      sourceSummary: "ઇનપુટમાંથી વાંચેલું લખાણ જુઓ",
      privacyLink: "ગોપનીયતા નીતિ",
      badges: { verified: 'તપાસાયેલ', unsupported: "ઇનપુટમાં નથી", contradicted: "વિરોધાભાસી", rule_failed: "તપાસ જરૂરી" }
    }
  };

  var REPORT_REASONS = [
    ["wrong_number", "Wrong number or amount"],
    ["wrong_date", "Wrong date or deadline"],
    ["wrong_document", "Wrong or missing document"],
    ["wrong_link", "Wrong link or helpline"],
    ["missing_info", "Important detail missing"],
    ["other", "Other mistake"]
  ];

  function currentLabels() {
    var lang = $("lang").value;
    return (I18N[lang] && I18N[lang].badges) || I18N.en.badges;
  }

  function applyI18n() {
    var lang = $("lang").value;
    var dict = I18N[lang] || I18N.en;
    document.documentElement.lang = lang;
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i++) {
      var key = nodes[i].getAttribute("data-i18n");
      if (dict[key] || I18N.en[key]) nodes[i].textContent = dict[key] || I18N.en[key];
    }
    updateSpeakButton();
    checkVoiceSupport();
  }

  /* ---------- crisp inline SVG status icons ---------- */
  function statusIcon(status) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "15");
    svg.setAttribute("height", "15");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2.4");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");

    function add(tag, attrs) {
      var node = document.createElementNS(SVG_NS, tag);
      for (var k in attrs) node.setAttribute(k, attrs[k]);
      svg.appendChild(node);
    }

    if (status === "verified" || status === "unlocked") {
      add("circle", { cx: "12", cy: "12", r: "9" });
      add("polyline", { points: "9 12.5 11.2 14.7 15.5 9.8" });
    } else if (status === "contradicted") {
      add("circle", { cx: "12", cy: "12", r: "9" });
      add("line", { x1: "15", y1: "9", x2: "9", y2: "15" });
      add("line", { x1: "9", y1: "9", x2: "15", y2: "15" });
    } else if (status === "locked") {
      add("rect", { x: "5", y: "11", width: "14", height: "10", rx: "2" });
      add("path", { d: "M8 11V7a4 4 0 0 1 8 0v4" });
    } else {
      add("path", { d: "M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" });
      add("line", { x1: "12", y1: "9", x2: "12", y2: "13" });
      add("line", { x1: "12", y1: "17", x2: "12.01", y2: "17" });
    }
    return svg;
  }

  /* ---------- tabs ---------- */
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));

  function selectTab(tab) {
    tabs.forEach(function (t) {
      var on = t === tab;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.classList.toggle("is-active", on);
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute("aria-controls")).hidden = !on;
    });
    tab.focus();
  }

  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { selectTab(tab); });
    tab.addEventListener("keydown", function (e) {
      var next = null;
      if (e.key === "ArrowRight") next = tabs[(i + 1) % tabs.length];
      if (e.key === "ArrowLeft") next = tabs[(i - 1 + tabs.length) % tabs.length];
      if (e.key === "Home") next = tabs[0];
      if (e.key === "End") next = tabs[tabs.length - 1];
      if (next) { e.preventDefault(); selectTab(next); }
    });
  });

  /* ---------- client-side image downscale & HEIC check ---------- */
  function isHeicFile(file) {
    var name = (file.name || "").toLowerCase();
    var type = (file.type || "").toLowerCase();
    return type.indexOf("heic") >= 0 || type.indexOf("heif") >= 0 || /\.heic$|\.heif$/.test(name);
  }

  function isImageFile(file) {
    var type = (file.type || "").toLowerCase();
    var name = (file.name || "").toLowerCase();
    if (type === "application/pdf" || /\.pdf$/.test(name)) return false;
    return type.indexOf("image/") === 0 || /\.(jpe?g|png|webp|heic|heif)$/.test(name);
  }

  function decodeImage(file) {
    if (typeof createImageBitmap === "function") {
      return createImageBitmap(file).then(function (bmp) {
        return { width: bmp.width, height: bmp.height, draw: function (ctx, w, h) { ctx.drawImage(bmp, 0, 0, w, h); bmp.close(); } };
      });
    }
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file);
      var img = new Image();
      img.onload = function () {
        resolve({ width: img.naturalWidth, height: img.naturalHeight, draw: function (ctx, w, h) { ctx.drawImage(img, 0, 0, w, h); URL.revokeObjectURL(url); } });
      };
      img.onerror = function () {
        URL.revokeObjectURL(url);
        reject(new Error("decode failed"));
      };
      img.src = url;
    });
  }

  function downscaleImage(file) {
    var maxEdge = 1600;
    return decodeImage(file).then(function (src) {
      var scale = Math.min(1, maxEdge / Math.max(src.width, src.height));
      var w = Math.max(1, Math.round(src.width * scale));
      var h = Math.max(1, Math.round(src.height * scale));
      var canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      var ctx = canvas.getContext("2d");
      src.draw(ctx, w, h);
      return new Promise(function (resolve, reject) {
        canvas.toBlob(function (blob) {
          if (!blob) { reject(new Error("Canvas export failed")); return; }
          var stem = (file.name || "notice").replace(/\.[^.]+$/, "");
          var resized = new File([blob], stem + ".jpg", { type: "image/jpeg" });
          resolve({ file: resized, origKB: Math.round(file.size / 1024), newKB: Math.round(resized.size / 1024) });
        }, "image/jpeg", 0.85);
      });
    });
  }

  /* ---------- file selection & drag-and-drop ---------- */
  function setFile(file, label, kind) {
    state.file = null;
    state.resizePromise = null;
    if (!file) {
      if (label) label.textContent = "";
      return;
    }
    if (kind === "photo" && isImageFile(file)) {
      if (label) label.textContent = "Preparing photo (" + Math.round(file.size / 1024) + " KB)...";
      state.resizePromise = downscaleImage(file).then(function (res) {
        state.file = res.file;
        if (label) {
          label.textContent = "Selected: " + res.file.name + " (resized " + res.origKB + " KB \u2192 " + res.newKB + " KB)";
        }
        setStatus("", false);
      }).catch(function () {
        if (isHeicFile(file)) {
          state.file = null;
          var msg = "This browser cannot open HEIC photos. On iPhone: Settings \u2192 Camera \u2192 Formats \u2192 Most Compatible (JPEG), or take a screenshot and upload that.";
          if (label) label.textContent = msg;
          setStatus(msg, true);
        } else {
          state.file = file;
          if (label) label.textContent = "Selected: " + file.name + " (" + Math.round(file.size / 1024) + " KB)";
        }
      });
      selectTab($("tab-photo"));
      return;
    }

    state.file = file;
    if (label) label.textContent = "Selected: " + file.name + " (" + Math.round(file.size / 1024) + " KB)";
    tabs.forEach(function (t) {
      if (t.id === (file.type.indexOf("audio") === 0 ? "tab-voice" : "tab-photo")) selectTab(t);
    });
  }

  $("photoInput").addEventListener("change", function (e) { setFile(e.target.files[0], $("photoName"), "photo"); });
  $("voiceInput").addEventListener("change", function (e) { setFile(e.target.files[0], $("voiceName"), "voice"); });

  var photoDrop = $("photoDrop");
  if (photoDrop) {
    ["dragenter", "dragover"].forEach(function (ev) {
      photoDrop.addEventListener(ev, function (e) {
        e.preventDefault();
        photoDrop.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      photoDrop.addEventListener(ev, function (e) {
        e.preventDefault();
        photoDrop.classList.remove("is-dragover");
      });
    });
    photoDrop.addEventListener("drop", function (e) {
      var files = e.dataTransfer && e.dataTransfer.files;
      if (files && files[0]) {
        var f = files[0];
        if (f.type.indexOf("audio") === 0) setFile(f, $("voiceName"), "voice");
        else setFile(f, $("photoName"), "photo");
      }
    });
  }

  /* ---------- recording ---------- */
  $("recordBtn").addEventListener("click", async function () {
    var btn = $("recordBtn");
    var btnLabel = btn.querySelector("span") || btn;
    if (state.recorder && state.recorder.state === "recording") {
      state.recorder.stop();
      return;
    }
    if (!navigator.mediaDevices || !window.MediaRecorder) {
      $("recordStatus").textContent = "This browser cannot record audio. Upload a voice note instead.";
      return;
    }
    try {
      var stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.chunks = [];
      var recorder = new MediaRecorder(stream);
      state.recorder = recorder;
      recorder.ondataavailable = function (e) { if (e.data.size) state.chunks.push(e.data); };
      recorder.onstop = function () {
        stream.getTracks().forEach(function (t) { t.stop(); });
        var blob = new Blob(state.chunks, { type: state.chunks[0] ? state.chunks[0].type : "audio/webm" });
        var ext = (blob.type.indexOf("mp4") >= 0) ? "m4a" : "webm";
        var file = new File([blob], "recording." + ext, { type: blob.type });
        state.file = file;
        state.resizePromise = null;
        $("recordStatus").textContent = "Recorded " + Math.round(blob.size / 1024) + " KB - ready to check.";
        btnLabel.textContent = (I18N[$("lang").value] || I18N.en).recordBtn;
      };
      recorder.start();
      btnLabel.textContent = "Stop recording";
      $("recordStatus").textContent = "Recording... speak clearly about the scheme.";
    } catch (err) {
      $("recordStatus").textContent = "Microphone blocked: " + err.message + ". You can upload a file instead.";
    }
  });

  /* ---------- status helpers ---------- */
  function setStatus(msg, isError) {
    var el = $("status");
    el.textContent = msg || "";
    el.classList.toggle("err", !!isError);
  }

  function busy(on, label) {
    state.busy = on;
    $("analyseBtn").disabled = on;
    if (on) setStatus(label || "Reading your input and checking every claim...", false);
  }

  /* ---------- analyse ---------- */
  function payload() {
    var fd = new FormData();
    fd.append("language", $("lang").value);
    fd.append("consent", $("analysisConsent").checked ? "true" : "false");
    var text = $("textInput").value.trim();
    if (state.file) fd.append("file", state.file, state.file.name);
    else if (text) fd.append("text", text);
    else return null;
    return fd;
  }

  async function analyse() {
    if (state.busy || state.acknowledging) return;
    stopSpeech();
    if (state.resizePromise) {
      await state.resizePromise;
    }
    var body = payload();
    if (!body) {
      setStatus("Add a photo, a voice note or paste some text first.", true);
      return;
    }
    if (!$("analysisConsent").checked) {
      setStatus("Please review the privacy notice and agree before sending this input.", true);
      $("analysisConsent").focus();
      return;
    }
    busy(true);
    try {
      var res = await fetch("/api/analyze", { method: "POST", body: body });
      var data = await res.json().catch(function () { return {}; });
      if (!res.ok) throw new Error(data.detail || ("Server error " + res.status));
      if (data.meta && data.meta.live_ai && currentHealth) {
        updateLiveMode(!!currentHealth.assistant_ready, currentHealth);
      }
      state.sessionId = data.session_id;
      state.report = data.report;
      state.extraction = data.extraction;
      state.acknowledged = new Set();
      render(data);
      setStatus("Checked. " + data.report.headline, false);
      $("result").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      if (res && res.status >= 500) updateLiveMode(false);
      setStatus(err.message || "Something went wrong. Please try again.", true);
    } finally {
      busy(false);
    }
  }

  /* ---------- render ---------- */
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function buildReportControl(claimId) {
    var wrap = el("div", "report-row");
    var trigger = el("button", "report-btn", "Report error");
    trigger.type = "button";
    wrap.appendChild(trigger);

    trigger.addEventListener("click", function () {
      if (wrap.querySelector("select")) return;
      var sel = el("select", "report-select");
      sel.setAttribute("aria-label", "Reason this item is wrong");
      REPORT_REASONS.forEach(function (pair) {
        var opt = document.createElement("option");
        opt.value = pair[0];
        opt.textContent = pair[1];
        sel.appendChild(opt);
      });
      var send = el("button", "report-btn", "Send");
      send.type = "button";
      send.addEventListener("click", async function () {
        send.disabled = true;
        try {
          var res = await fetch("/api/report", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ claim_id: claimId, reason: sel.value })
          });
          if (!res.ok) throw new Error("Report failed");
          wrap.textContent = "";
          var done = el("button", "report-btn", "Reported");
          done.type = "button";
          done.disabled = true;
          wrap.appendChild(done);
        } catch (err) {
          send.disabled = false;
          setStatus("Could not send error report right now.", true);
        }
      });
      trigger.hidden = true;
      wrap.appendChild(sel);
      wrap.appendChild(send);
    });
    return wrap;
  }

  function renderVerificationSummary(report) {
    var box = $("verifySummary");
    var total = report.checks ? report.checks.length : 0;
    if (!total) { box.hidden = true; return; }
    box.hidden = false;

    var counts = report.counts || {};
    var verified = counts.verified || 0;
    var warnCount = (counts.unsupported || 0) + (counts.rule_failed || 0);
    var badCount = counts.contradicted || 0;
    var pct = Math.round((verified / total) * 100);

    $("verifyPctLabel").textContent = verified + " of " + total + " claims matched to your notice (" + pct + "%)";

    var pills = $("verifyPills");
    pills.textContent = "";
    pills.appendChild(el("span", "stat-pill ok", verified + " Matched"));
    if (warnCount > 0) pills.appendChild(el("span", "stat-pill warn", warnCount + " Needs review"));
    if (badCount > 0) pills.appendChild(el("span", "stat-pill bad", badCount + " Contradicted"));

    var track = $("verifyProgress");
    track.setAttribute("aria-valuenow", String(pct));
    var fill = $("verifyProgressFill");
    fill.style.width = pct + "%";
    fill.className = "progress-fill" +
      (report.decision === "blocked" ? " is-blocked" : ((warnCount + badCount) > 0 ? " has-flags" : ""));
  }

  function render(data) {
    var report = data.report;
    var ex = data.extraction;
    var labels = currentLabels();

    $("result").hidden = false;

    var meta = data.meta || {};
    $("mockNotice").hidden = !meta.mock;

    var decision = $("decision");
    decision.className = "decision " + report.decision;
    decision.textContent = report.decision === "needs_confirmation"
      ? ((report.counts.verified || 0) + " of " + report.checks.length + " claims matched your notice. Review the highlighted item(s) below before acting.")
      : report.headline;

    renderVerificationSummary(report);

    $("schemeName").textContent = ex.scheme_name || "Scheme name not printed in this notice";
    $("summary").textContent = ex.summary || "";

    var list = $("checks");
    list.textContent = "";
    report.checks.forEach(function (check) {
      var li = el("li", check.status);
      var head = el("div", "check-head");
      var left = el("div");
      left.appendChild(el("span", "check-label", check.label));
      if (check.value) left.appendChild(el("p", "check-value", check.value));
      head.appendChild(left);

      var badge = el("span", "badge " + check.status);
      badge.appendChild(statusIcon(check.status));
      badge.appendChild(document.createTextNode(labels[check.status] || check.status));
      head.appendChild(badge);

      li.appendChild(head);
      li.appendChild(el("p", "reason", check.reason));
      if (check.source_quote) li.appendChild(el("p", "quote", "\u201C" + check.source_quote + "\u201D"));
      li.appendChild(buildReportControl(check.claim_id));
      list.appendChild(li);
    });

    renderConfirm(report);
    renderActions(data.actions);
    checkVoiceSupport();

    $("sourceText").textContent = ex.source_text || "(nothing read)";
    $("meta").textContent =
      "Engine: " + meta.model + (meta.mock ? " (offline demo mode)" : "") +
      " \u00B7 " + (meta.elapsed_ms || 0) + " ms \u00B7 gates run: " + report.checks_run.join(", ");
  }

  function renderConfirm(report) {
    var flagged = report.checks.filter(function (c) { return c.status !== "verified"; });
    var block = $("confirmBlock");
    var ul = $("confirmList");
    ul.textContent = "";
    if (!flagged.length) { block.hidden = true; return; }
    block.hidden = false;
    flagged.forEach(function (check) {
      var li = el("li");
      var label = el("label");
      var box = document.createElement("input");
      box.type = "checkbox";
      box.value = check.claim_id;
      box.checked = state.acknowledged.has(check.claim_id);
      box.addEventListener("change", function () { onAcknowledge(box); });
      var span = el("span", null, (check.label + ": " + (check.value || "item")) + " \u2014 " + check.reason);
      label.appendChild(box);
      label.appendChild(span);
      li.appendChild(label);
      ul.appendChild(li);
    });
  }

  function renderActions(actions) {
    var box = $("nextSteps");
    box.textContent = "";
    box.classList.toggle("locked", !actions.allowed);
    var statusBanner = el("p", actions.allowed ? "unlocked-msg" : "locked-msg");
    statusBanner.appendChild(statusIcon(actions.allowed ? "unlocked" : "locked"));
    statusBanner.appendChild(document.createTextNode(actions.message));
    box.appendChild(statusBanner);
    var ol = el("ol");
    actions.steps.forEach(function (step) { ol.appendChild(el("li", null, step)); });
    box.appendChild(ol);
  }

  async function onAcknowledge(box) {
    if (state.acknowledging) return;
    var previous = new Set(state.acknowledged);
    if (box.checked) state.acknowledged.add(box.value);
    else state.acknowledged.delete(box.value);
    state.acknowledging = true;
    $("analyseBtn").disabled = true;
    syncConfirmInputs();
    try {
      var res = await fetch("/api/acknowledge", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: state.sessionId, claim_ids: Array.from(state.acknowledged) })
      });
      var data = await res.json().catch(function () { return {}; });
      if (!res.ok) throw new Error(data.detail || ("Server error " + res.status));
      if (Array.isArray(data.acknowledged)) state.acknowledged = new Set(data.acknowledged);
      renderActions(data.actions);
    } catch (err) {
      setStatus(err.message, true);
      state.acknowledged = previous;
    } finally {
      state.acknowledging = false;
      $("analyseBtn").disabled = state.busy;
      syncConfirmInputs();
    }
  }

  function syncConfirmInputs() {
    var boxes = $("confirmList").querySelectorAll('input[type="checkbox"]');
    for (var i = 0; i < boxes.length; i++) {
      boxes[i].checked = state.acknowledged.has(boxes[i].value);
      boxes[i].disabled = state.acknowledging;
    }
  }

  /* ---------- speech ---------- */
  function findVoiceForLang(langCode) {
    if (!("speechSynthesis" in window)) return { known: false, voice: null };
    var voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return { known: false, voice: null };
    var target = (SPEECH_LANG[langCode] || "en-IN").toLowerCase();
    var prefix = target.split("-")[0];
    for (var i = 0; i < voices.length; i++) {
      var vl = (voices[i].lang || "").toLowerCase();
      if (vl === target || vl.indexOf(prefix + "-") === 0 || vl === prefix) {
        return { known: true, voice: voices[i] };
      }
    }
    return { known: true, voice: null };
  }

  function checkVoiceSupport() {
    var msgEl = $("voiceSupportMsg");
    if (!msgEl) return true;
    var lang = $("lang").value;
    if (!("speechSynthesis" in window)) {
      msgEl.hidden = false;
      msgEl.textContent = "Read aloud is not supported in this browser.";
      return false;
    }
    var info = findVoiceForLang(lang);
    if (info.known && !info.voice) {
      msgEl.hidden = false;
      msgEl.textContent = "No " + (LANG_LABELS[lang] || lang) + " voice is installed on this browser for Read aloud. Read or print the checklist below instead.";
      return false;
    }
    msgEl.hidden = true;
    msgEl.textContent = "";
    return true;
  }

  if ("speechSynthesis" in window && "onvoiceschanged" in window.speechSynthesis) {
    window.speechSynthesis.onvoiceschanged = checkVoiceSupport;
  }

  function updateSpeakButton() {
    var button = $("speakBtn");
    var label = button.querySelector("[data-i18n='speakBtn']");
    var dict = I18N[$("lang").value] || I18N.en;
    if (label) label.textContent = state.speaking ? (dict.stopSpeakBtn || I18N.en.stopSpeakBtn) : (dict.speakBtn || I18N.en.speakBtn);
    button.setAttribute("aria-pressed", state.speaking ? "true" : "false");
  }

  function stopSpeech() {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    state.activeUtterance = null;
    state.speaking = false;
    updateSpeakButton();
  }

  function speak() {
    if (!("speechSynthesis" in window)) { setStatus("This browser cannot read aloud.", true); return; }
    if (state.speaking || window.speechSynthesis.speaking || window.speechSynthesis.pending) {
      stopSpeech();
      return;
    }
    var lang = $("lang").value;
    var info = findVoiceForLang(lang);
    if (info.known && !info.voice) {
      var msg = "No " + (LANG_LABELS[lang] || lang) + " voice is installed on this browser. Refusing to read in the wrong language.";
      checkVoiceSupport();
      setStatus(msg, true);
      return;
    }
    if (!state.report) return;
    var ex = state.extraction;
    var labels = currentLabels();
    var parts = [ex.scheme_name, ex.summary];
    state.report.checks.forEach(function (c) {
      parts.push(c.label + ": " + (c.value || "") + ". " + (labels[c.status] || c.status) + ".");
    });
    var text = parts.filter(Boolean).join(". ");
    var utter = new SpeechSynthesisUtterance(text);
    utter.lang = SPEECH_LANG[lang] || "en-IN";
    if (info.voice) utter.voice = info.voice;
    utter.rate = 0.95;
    utter.onend = function () {
      if (state.activeUtterance === utter) stopSpeech();
    };
    utter.onerror = function () {
      if (state.activeUtterance === utter) stopSpeech();
    };
    state.activeUtterance = utter;
    state.speaking = true;
    updateSpeakButton();
    try {
      window.speechSynthesis.speak(utter);
    } catch (err) {
      stopSpeech();
      setStatus("This browser could not start Read aloud.", true);
    }
  }

  /* ---------- wire up ---------- */
  $("lang").addEventListener("change", function () { stopSpeech(); applyI18n(); });
  $("analyseBtn").addEventListener("click", analyse);
  $("speakBtn").addEventListener("click", speak);
  $("printBtn").addEventListener("click", function () { window.print(); });
  $("resetBtn").addEventListener("click", function () {
    stopSpeech();
    state.file = null;
    state.resizePromise = null;
    state.sessionId = null;
    state.report = null;
    $("photoInput").value = "";
    $("voiceInput").value = "";
    $("textInput").value = "";
    $("photoName").textContent = "";
    $("voiceName").textContent = "";
    $("recordStatus").textContent = "Not recording";
    $("result").hidden = true;
    setStatus("", false);
  });

  var contrastBtn = $("contrastBtn");
  function applyContrast(on) {
    document.body.classList.toggle("hc", on);
    contrastBtn.setAttribute("aria-pressed", on ? "true" : "false");
    try { localStorage.setItem("saathi-hc", on ? "1" : "0"); } catch (e) {}
  }
  contrastBtn.addEventListener("click", function () {
    applyContrast(!document.body.classList.contains("hc"));
  });
  try { if (localStorage.getItem("saathi-hc") === "1") applyContrast(true); } catch (e) {}

  var menuToggle = $("menuToggle");
  var primaryNav = $("primaryNav");
  if (menuToggle && primaryNav) {
    menuToggle.addEventListener("click", function () {
      var open = menuToggle.getAttribute("aria-expanded") !== "true";
      menuToggle.setAttribute("aria-expanded", String(open));
      menuToggle.setAttribute("aria-label", open ? "Close navigation menu" : "Open navigation menu");
      primaryNav.classList.toggle("is-open", open);
    });
    primaryNav.addEventListener("click", function (event) {
      if (event.target.closest("a")) {
        menuToggle.setAttribute("aria-expanded", "false");
        menuToggle.setAttribute("aria-label", "Open navigation menu");
        primaryNav.classList.remove("is-open");
      }
    });
  }

  var assistantMode = $("assistantMode");
  var assistantForm = $("assistantForm");
  var assistantAnswer = $("assistantAnswer");
  var assistantStatus = $("assistantStatus");
  var currentHealth = null;
  var schemeSearchForm = $("schemeSearchForm");
  var schemeSearch = $("schemeSearch");
  var schemeSuggestions = $("schemeSuggestions");
  var schemeSearchStatus = $("schemeSearchStatus");
  var schemeSelection = $("schemeSelection");
  var selectedSchemeName = $("schemeSelectedName");
  var selectedSchemeLink = $("schemeSelectedLink");
  var selectedScheme = null;
  var schemeSearchTimer = null;
  var schemeSearchController = null;

  function hideSchemeSuggestions() {
    if (!schemeSuggestions) return;
    schemeSuggestions.hidden = true;
    schemeSuggestions.textContent = "";
    schemeSearch.setAttribute("aria-expanded", "false");
  }

  function clearSelectedScheme() {
    selectedScheme = null;
    if (schemeSelection) schemeSelection.hidden = true;
  }

  function selectOfficialScheme(scheme) {
    selectedScheme = scheme;
    schemeSearch.value = scheme.name;
    selectedSchemeName.textContent = scheme.name;
    var target = "https://search.myscheme.gov.in/search";
    try {
      var candidate = new URL(scheme.url || target);
      if (candidate.protocol === "https:" && ["search.myscheme.gov.in", "myscheme.gov.in", "www.myscheme.gov.in"].indexOf(candidate.hostname) !== -1) target = candidate.href;
    } catch (error) {}
    selectedSchemeLink.href = target;
    schemeSelection.hidden = false;
    schemeSearchStatus.textContent = "Selected “" + scheme.name + "” from the official myScheme catalogue.";
    hideSchemeSuggestions();
  }

  async function searchOfficialSchemes(query) {
    if (!schemeSuggestions || !schemeSearchStatus) return;
    if (schemeSearchController) schemeSearchController.abort();
    schemeSearchController = new AbortController();
    var controller = schemeSearchController;
    schemeSearchStatus.textContent = "Searching the official myScheme catalogue…";
    hideSchemeSuggestions();
    try {
      var response = await fetch("/api/schemes/autocomplete?q=" + encodeURIComponent(query) + "&lang=" + encodeURIComponent($("lang").value || "en"), { signal: controller.signal });
      var payload = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(payload.detail || "Official scheme search could not be completed.");
      if (controller !== schemeSearchController) return;
      var schemes = Array.isArray(payload.schemes) ? payload.schemes : [];
      schemeSuggestions.textContent = "";
      schemes.forEach(function (scheme) {
        if (!scheme || typeof scheme.name !== "string" || !scheme.name.trim()) return;
        var option = document.createElement("button");
        option.type = "button";
        option.className = "scheme-suggestion";
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        option.textContent = scheme.name;
        option.addEventListener("click", function () { selectOfficialScheme(scheme); });
        schemeSuggestions.appendChild(option);
      });
      if (schemeSuggestions.children.length) {
        schemeSuggestions.hidden = false;
        schemeSearch.setAttribute("aria-expanded", "true");
        schemeSearchStatus.textContent = "Select a scheme to add its official name to this page.";
      } else {
        schemeSearchStatus.textContent = "No matching schemes were returned. Try another name or open the full official catalogue.";
      }
    } catch (error) {
      if (error.name === "AbortError") return;
      if (controller !== schemeSearchController) return;
      schemeSearchStatus.textContent = error.message;
      hideSchemeSuggestions();
    }
  }

  if (schemeSearchForm && schemeSearch) schemeSearchForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var query = schemeSearch.value.trim();
    if (query.length < 2) {
      schemeSearchStatus.textContent = "Enter at least two characters to search the official catalogue.";
      schemeSearch.focus();
      return;
    }
    clearSelectedScheme();
    if (schemeSearchTimer) window.clearTimeout(schemeSearchTimer);
    searchOfficialSchemes(query);
  });

  if (schemeSearch) schemeSearch.addEventListener("input", function () {
    var query = schemeSearch.value.trim();
    clearSelectedScheme();
    if (schemeSearchTimer) window.clearTimeout(schemeSearchTimer);
    if (schemeSearchController) schemeSearchController.abort();
    if (query.length < 2) {
      hideSchemeSuggestions();
      schemeSearchStatus.textContent = "Search results come from the official myScheme catalogue. The AI Assistant is optional and is not used for this search.";
      return;
    }
    schemeSearchTimer = window.setTimeout(function () { searchOfficialSchemes(query); }, 300);
  });

  var clearSchemeSelection = $("schemeClearSelection");
  if (clearSchemeSelection) clearSchemeSelection.addEventListener("click", function () {
    clearSelectedScheme();
    schemeSearch.focus();
  });

  document.addEventListener("click", function (event) {
    if (schemeSuggestions && schemeSearchForm && !schemeSearchForm.contains(event.target) && !schemeSuggestions.contains(event.target)) hideSchemeSuggestions();
  });
  fetch("/api/health").then(function (r) { return r.json(); }).then(function (h) {
    updateLiveMode(!!h.assistant_ready, h);
  }).catch(function () { updateLiveMode(false); });

  function updateLiveMode(live, health) {
    if (!assistantMode) return;
    if (health) currentHealth = health;
    health = health || currentHealth;
    assistantMode.textContent = live ? "Live AI Mode" : (health && health.mock ? "Offline demo" : (health && !health.tavily_configured ? "Search setup required" : (health && health.gemini_configured ? "Connection unavailable" : "Setup required")));
    assistantMode.classList.toggle("is-ready", !!live);
    assistantMode.title = live ? "Gemini and Tavily Search are configured" : "The assistant requires Gemini and Tavily Search configuration";
  }

  if (assistantForm) assistantForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    var question = $("assistantQuestion").value.trim();
    if (!question) return;
    if (!$("assistantConsent").checked) {
      assistantStatus.textContent = "Please review the privacy notice and agree before sending your question.";
      $("assistantConsent").focus();
      return;
    }
    var send = $("assistantSend");
    send.disabled = true;
    assistantStatus.textContent = "Checking official sources…";
    assistantAnswer.hidden = true;
    assistantAnswer.textContent = "";
    var response;
    try {
      response = await fetch("/api/assistant", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question, language: $("lang").value, consent: true })
      });
      var payload = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(payload.detail || "The assistant could not respond. Please try the official scheme directory.");
      var answerText = el("p", "assistant-answer-text", payload.answer || "No answer was returned.");
      assistantAnswer.appendChild(answerText);
      if (Array.isArray(payload.sources) && payload.sources.length) {
        var heading = el("strong", "assistant-source-heading", "Official sources");
        assistantAnswer.appendChild(heading);
        var links = el("ul", "assistant-sources");
        payload.sources.forEach(function (source, index) {
          try {
            var url = new URL(source.url);
            if (url.protocol !== "https:" || !/(^|\\.)gov\\.in$/.test(url.hostname)) return;
            var item = el("li"); var link = el("a", null, "[" + (index + 1) + "] " + (source.title || url.hostname));
            link.href = url.href; link.target = "_blank"; link.rel = "noopener noreferrer";
            item.appendChild(link); links.appendChild(item);
          } catch (e) {}
        });
        if (links.children.length) assistantAnswer.appendChild(links);
      }
      assistantAnswer.appendChild(el("p", "assistant-disclaimer", "Use these links to confirm current eligibility and application steps. The assistant cannot submit an application or guarantee approval."));
      assistantAnswer.hidden = false;
      updateLiveMode(true);
      assistantStatus.textContent = "Answer ready. Please confirm details on the linked government sites.";
    } catch (error) {
      if (response && (response.status >= 500 || response.status === 429)) updateLiveMode(false);
      assistantStatus.textContent = error.message;
    }
    finally { send.disabled = false; }
  });

  applyI18n();

  fetch("/api/health").then(function (r) { return r.json(); }).then(function (h) {
    if (h && h.version) $("stamp").textContent = h.version + " \u00B7 " + h.build + (h.live_ai ? " \u00B7 Live AI Mode" : (h.mock ? " \u00B7 offline demo mode" : " \u00B7 AI not connected"));
  }).catch(function () {});
})();
