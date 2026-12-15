"""
Full native Help pages (hb1..hb12) for all 13 non-English languages supported by LakshmanMusic:
hi (Hindi), bn (Bengali), ar (Arabic), de (German), es (Spanish), fr (French),
ja (Japanese), my (Burmese), pa (Punjabi), pt (Portuguese), ru (Russian),
tr (Turkish), zh (Chinese). English (en) is served from strings/helpers.py.
"""

from __future__ import annotations

from typing import Dict

LOCALIZED_HELP_PAGES: Dict[str, Dict[str, str]] = {
    "hi": {
        "hb1": (
            "<b><u>❖ एडमिन कमांड्स :</u></b>\n\n"
            "• <b>/pause</b> — चल रहे गाने को रोकें (नया Now Playing कार्ड तुरंत आता है)\n"
            "• <b>/resume</b> — रुके हुए गाने को फिर से चलाएं (नया Now Playing कार्ड तुरंत आता है)\n"
            "• <b>/replay</b> — वर्तमान गाने को 00:00 से फिर चलाएं\n"
            "• <b>/skip</b> — अगले गाने पर जाएं\n"
            "• <b>/stop या /end</b> — गाना बंद करें और कतार साफ़ करें\n"
            "• <b>/queuelimit [1-25 | off]</b> — प्रति यूज़र अधिकतम क्यू लिमिट सेट करें\n"
            "• <b>/dplay [on | off]</b> — ग्रुप में डुप्लीकेट गाना जोड़ना चालू/बंद करें\n"
            "• <b>/seek &lt;सेकंड&gt; / /seekback</b> — गाने को आगे/पीछे बढ़ाएं\n"
            "• <b>/speed</b> — प्लेबैक स्पीड बदलें (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — लाइव ऑडियो इफेक्ट्स\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — स्लीप टाइमर सेट करें\n"
            "• <b>/loop [1-10 | off]</b> &amp; <b>/shuffle</b> — लूप व शफल\n"
            "• <b>/voteskip on | off</b> — ग्रुप में वोट-स्किप चालू/बंद करें\n"
            "• <b>/wrapped auto on | off</b> — साप्ताहिक ऑटो-रैप्ड चालू/बंद करें\n"
            "• <b>/invite on | off</b> — वीसी इनवाइट बॉक्स चालू/बंद करें\n"
            "• <b>/joiningcard on | off</b> — वीसी जॉइनिंग कार्ड चालू/बंद करें\n"
            "• <b>/vccard on | off</b> — VC स्टार्ट व एंड समरी कार्ड चालू/बंद करें\n"
            "• <b>/mplay on | off</b> — ग्रुप में म्यूज़िक (<code>/play</code> व <code>/vplay</code>) चालू/बंद करें\n"
            "• <b>/reload</b> — ग्रुप एडमिन कैश रिफ्रेश करें"
        ),
        "hb2": (
            "<b><u>❖ ऑथ (Auth) यूज़र्स :</u></b>\n\n"
            "• <b>/auth [यूज़रनेम / आईडी / रिप्लाई]</b> — यूज़र को म्यूज़िक एडमिन अधिकार दें\n"
            "• <b>/unauth [यूज़रनेम / आईडी / रिप्लाई]</b> — यूज़र को ऑथ सूची से हटाएं\n"
            "• <b>/authusers</b> — ग्रुप के ऑथ यूज़र्स की सूची देखें"
        ),
        "hb3": (
            "<b><u>❖ ब्लैकलिस्ट और ब्लॉक [सुडो] :</u></b>\n\n"
            "• <b>/blacklistchat [चैट आईडी]</b> — चैट को ब्लैकलिस्ट करें\n"
            "• <b>/whitelistchat [चैट आईडी]</b> — ब्लैकलिस्ट चैट को हटाएं\n"
            "• <b>/blacklistedchat</b> — ब्लैकलिस्ट चैट्स की सूची देखें\n"
            "• <b>/block [यूज़र / रिप्लाई]</b> — यूज़र को बॉट से ब्लॉक करें\n"
            "• <b>/unblock [यूज़र / रिप्लाई]</b> — यूज़र को अनब्लॉक करें\n"
            "• <b>/blocked</b> — ब्लॉक किए गए यूज़र्स की सूची देखें"
        ),
        "hb4": (
            "<b><u>❖ ब्रॉडकास्ट [सुडो] :</u></b>\n\n"
            "• <b>/broadcast [मैसेज या रिप्लाई]</b> — इंटरएक्टिव ब्रॉडकास्ट पैनल खोलें (यूज़र्स / ग्रुप्स × नॉर्मल / कोटेड)\n"
            "• <code>-user</code> — सभी DM यूज़र्स को भेजें\n"
            "• <code>-group</code> — सभी ग्रुप्स में भेजें\n"
            "• <code>-pin</code> — ग्रुप्स में मैसेज पिन करें\n"
            "• <code>-quoted</code> / <code>-normal</code> — फॉरवर्ड कोट या सादा कॉपी"
        ),
        "hb5": (
            "<b><u>❖ पिंग और स्टैट्स :</u></b>\n\n"
            "• <b>/ping</b> — बॉट का लाइव पिंग और सिस्टम स्टेटस देखें\n"
            "• <b>/stats</b> — बॉट के ग्लोबल स्टैट्स देखें (DM और ग्रुप दोनों में)"
        ),
        "hb6": (
            "<b><u>❖ प्ले और लिसनर कमांड्स :</u></b>\n\n"
            "• <b>/play &lt;नाम, लिंक या रिप्लाई&gt;</b> — वॉइस चैट में ऑडियो, लिंक, टेलीग्राम ऑडियो या शेयर की गई प्लेलिस्ट चलाएं\n"
            "• <b>/vplay &lt;नाम, लिंक या वीडियो रिप्लाई&gt;</b> — वीडियो चैट में वीडियो चलाएं\n"
            "• <b>/playforce / /vplayforce</b> — तुरंत नया गाना चलाएं (एडमिन)\n"
            "• <b>/playmode</b> — ग्रुप प्ले मोड बदलें\n"
            "• <b>/queue</b> — आने वाले गानों की सूची देखें\n"
            "• <b>/recents</b> — आपके पिछले 10 गानों की ऑटो-प्लेलिस्ट\n"
            "• <b>/grouprecents</b> — ग्रुप के पिछले 15 गानों की ऑटो-प्लेलिस्ट\n"
            "• <b>/playlist [create | add | delete]</b> — क्लाउड प्लेलिस्ट बनाएं व शेयर करें\n"
            "• <b>/voteskip</b> — वोट करके गाना स्किप करें\n"
            "• <b>/topsongs</b> &amp; <b>/toplisteners</b> — ग्रुप के टॉप गाने व श्रोता\n"
            "• <b>/wrapped / /wrappedcard</b> — ग्रुप का HD म्यूज़िक रैप्ड कार्ड\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — 1-टैप मूड रेडियो"
        ),
        "hb7": (
            "<b><u>❖ सुडो और ओनर कमांड्स :</u></b>\n\n"
            "• <b>/clean</b> — डिस्क उपयोग देखें और कैश साफ़ करें\n"
            "• <b>/logs</b> — बॉट के लॉग्स पाएं\n"
            "• <b>/logger [enable | disable]</b> — लॉगिंग चालू/बंद करें\n"
            "• <b>/maintenance [enable | disable]</b> — मेंटेनेंस मोड\n"
            "• <b>/speedtest</b> — सर्वर स्पीड जांचें\n"
            "• <b>/restart</b> — बॉट रीस्टार्ट करें\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — ग्लोबल बैन प्रबंधन\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — सुडो यूज़र्स प्रबंधन\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — DM बटन लिंक सेट करें\n"
            "• <b>/setstart [इमोजी | स्टिकर रिप्लाई | off | default]</b> — 3-सेकंड <code>/start</code> स्टार्टअप इमोजी/स्टिकर बदलें"
        ),
        "hb8": (
            "<b><u>❖ सक्रिय वॉइस / वीडियो चैट्स [सुडो] :</u></b>\n\n"
            "• <b>/ac</b> — सक्रिय वॉइस व वीडियो चैट्स की गिनती\n"
            "• <b>/activevoice</b> — सभी सक्रिय वॉइस चैट्स की सूची\n"
            "• <b>/activevideo</b> — सभी सक्रिय वीडियो चैट्स की सूची\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — खाली VC ऑटो-एंड टाइमर\n"
            "• <b>/autoleave [enable | disable]</b> — निष्क्रिय असिस्टेंट ऑटो-लीव"
        ),
        "hb9": (
            "<b><u>❖ शुरुआत और सेटिंग्स :</u></b>\n\n"
            "• <b>/start</b> — बॉट मेनू और मिनी ऐप खोलें\n"
            "• <b>/help</b> — कमांड्स और पूरा गाइड (TXT + PDF) देखें\n"
            "• <b>/settings</b> — यूनिफाइड ग्रुप सेटिंग्स व 1-टैप कंट्रोल पैनल\n"
            "• <b>/lang</b> — 14 पूर्ण भाषाओं में से चुनें\n"
            "• <b>/reload</b> — ग्रुप एडमिन कैश रिफ्रेश करें\n"
            "• <b>/reboot</b> — चैट के लिए बॉट रीबूट करें"
        ),
        "hb10": (
            "<b><u>❖ लाइव VC ऑडियो FX और स्लीप टाइमर :</u></b>\n\n"
            "<b>🎛 ऑडियो इफेक्ट्स स्टूडियो (एडमिन) :</b>\n"
            "• <b>/fx</b> — लाइव ऑडियो इफेक्ट्स पैनल खोलें\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — प्लेबैक स्पीड बदलें (0.5x – 2.0x)\n\n"
            "<b>🌙 स्लीप टाइमर (एडमिन) :</b>\n"
            "• <b>/sleep</b> — क्विक स्लीप टाइमर बटन खोलें\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ रैप्ड, टॉप चार्ट्स, वोट-स्किप और क्विज़ :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD ग्रुप म्यूज़िक रैप्ड कार्ड\n"
            "• <b>/wrapped auto on | off</b> — साप्ताहिक ऑटो-रैप्ड (एडमिन)\n"
            "• <b>/topsongs [all]</b> &amp; <b>/toplisteners [all]</b> — टॉप चार्ट्स\n"
            "• <b>/voteskip [on | off]</b> — कम्युनिटी वोट-स्किप\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — ग्रुप कार्ड्स व म्यूज़िक कंट्रोल\n"
            "• <b>/quiz [on | off | now]</b> &amp; <b>/qlcard [all]</b> — डेली म्यूज़िक क्विज़ व लीडरबोर्ड"
        ),
        "hb12": (
            "<b><u>❖ मिनी ऐप और भाषा :</u></b>\n\n"
            "<b>🎧 म्यूज़िक मिनी ऐप :</b>\n"
            "• <b>/start</b> — मिनी ऐप और मेनू खोलें\n"
            "• होम डिस्कवरी, क्लाउड प्लेलिस्ट, My Recents (10), Group Recents (15) व शेयर लिंक\n"
            "• लाइव VC श्रोता गिनती, प्राइवेट DM लिरिक्स, ऑडियो FX और स्लीप टाइमर\n\n"
            "<b>🌐 भाषा :</b>\n"
            "• <b>/lang</b> — 14 भाषाओं में बॉट इस्तेमाल करें"
        ),
    },
    "bn": {
        "hb1": (
            "<b><u>❖ অ্যাডমিন কমান্ডস :</u></b>\n\n"
            "• <b>/pause</b> — চলমান গান বিরতি দিন\n"
            "• <b>/resume</b> — বিরতি দেওয়া গান আবার চালু করুন\n"
            "• <b>/replay</b> — বর্তমান গানটি 00:00 থেকে পুনরায় চালান\n"
            "• <b>/skip</b> — পরবর্তী গানে যান\n"
            "• <b>/stop বা /end</b> — গান বন্ধ করুন ও কিউ পরিষ্কার করুন\n"
            "• <b>/queuelimit [1-25 | off]</b> — প্রতি ইউজারের সর্বোচ্চ কিউ লিমিট সেট করুন\n"
            "• <b>/dplay [on | off]</b> — গ্রুপে ডুপ্লিকেট গান যোগ করা চালু/বন্ধ করুন\n"
            "• <b>/seek &lt;সেকেন্ড&gt; / /seekback</b> — গান সামনে/পেছনে নিন\n"
            "• <b>/speed</b> — গানের গতি পরিবর্তন করুন (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — লাইভ অডিও ইফেক্টস\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — স্লিপ টাইমার সেট করুন\n"
            "• <b>/loop [1-10 | off]</b> ও <b>/shuffle</b> — লুপ এবং শাফল\n"
            "• <b>/voteskip on | off</b> — গ্রুপে ভোট-স্কিপ চালু/বন্ধ করুন\n"
            "• <b>/wrapped auto on | off</b> — সাপ্তাহিক অটো-র‍্যাপড চালু/বন্ধ করুন\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — গ্রুপ কার্ড ও মিউজিক কন্ট্রোল\n"
            "• <b>/reload</b> — গ্রুপ অ্যাডমিন ক্যাশ রিফ্রেশ করুন"
        ),
        "hb2": (
            "<b><u>❖ অথ (Auth) ইউজার :</u></b>\n\n"
            "• <b>/auth [ইউজারনেম / আইডি / রিপ্লাই]</b> — মিউজিক অ্যাডমিন অনুমতি দিন\n"
            "• <b>/unauth [ইউজারনেম / আইডি / রিপ্লাই]</b> — অথ তালিকা থেকে সরান\n"
            "• <b>/authusers</b> — গ্রুপের অথ ইউজারদের তালিকা দেখুন"
        ),
        "hb3": (
            "<b><u>❖ ব্ল্যাকলিস্ট ও ব্লক [সুডো] :</u></b>\n\n"
            "• <b>/blacklistchat [চ্যাট আইডি]</b> — চ্যাট ব্ল্যাকলিস্ট করুন\n"
            "• <b>/whitelistchat [চ্যাট আইডি]</b> — ব্ল্যাকলিস্ট থেকে সরান\n"
            "• <b>/blacklistedchat</b> — ব্ল্যাকলিস্ট চ্যাটের তালিকা দেখুন\n"
            "• <b>/block [ইউজার / রিপ্লাই]</b> — ইউজার ব্লক করুন\n"
            "• <b>/unblock [ইউজার / রিপ্লাই]</b> — ইউজার আনব্লক করুন\n"
            "• <b>/blocked</b> — ব্লক করা ইউজারদের তালিকা দেখুন"
        ),
        "hb4": (
            "<b><u>❖ ব্রডকাস্ট [সুডো] :</u></b>\n\n"
            "• <b>/broadcast [মেসেজ বা রিপ্লাই]</b> — ইন্টারঅ্যাক্টিভ ব্রডকাস্ট প্যানেল খুলুন\n"
            "• <code>-user</code> — সব DM ইউজারকে পাঠান\n"
            "• <code>-group</code> — সব গ্রুপে পাঠান\n"
            "• <code>-pin</code> — গ্রুপে মেসেজ পিন করুন\n"
            "• <code>-quoted</code> / <code>-normal</code> — কোট ফরোয়ার্ড বা সাধারণ কপি"
        ),
        "hb5": (
            "<b><u>❖ পিং ও স্ট্যাটস :</u></b>\n\n"
            "• <b>/ping</b> — বটের লাইভ পিং ও সিস্টেম স্ট্যাটাস দেখুন\n"
            "• <b>/stats</b> — বটের গ্লোবাল স্ট্যাটাস দেখুন (DM ও গ্রুপ উভয় ক্ষেত্রেই)"
        ),
        "hb6": (
            "<b><u>❖ প্লে ও শ্রোতা কমান্ডস :</u></b>\n\n"
            "• <b>/play &lt;গানের নাম, লিংক বা রিপ্লাই&gt;</b> — ভয়েস চ্যাটে অডিও, লিংক বা শেয়ার করা প্লেলিস্ট চালান\n"
            "• <b>/vplay &lt;নাম, লিংক বা ভিডিও রিপ্লাই&gt;</b> — ভিডিও চ্যাটে ভিডিও চালান\n"
            "• <b>/playforce / /vplayforce</b> — সাথে সাথে নতুন গান চালান (অ্যাডমিন)\n"
            "• <b>/playmode</b> — গ্রুপ প্লে মোড পরিবর্তন করুন\n"
            "• <b>/queue</b> — আসন্ন গানের তালিকা দেখুন\n"
            "• <b>/recents</b> &amp; <b>/grouprecents</b> — আপনার ও গ্রুপের সাম্প্রতিক গানের অটো-প্লেলিস্ট\n"
            "• <b>/playlist [create | add | delete]</b> — ক্লাউড প্লেলিস্ট তৈরি ও শেয়ার করুন\n"
            "• <b>/voteskip</b> — ভোট দিয়ে গান স্কিপ করুন\n"
            "• <b>/topsongs</b> &amp; <b>/toplisteners</b> — গ্রুপের সেরা গান ও শ্রোতা\n"
            "• <b>/wrapped / /wrappedcard</b> — গ্রুপের HD মিউজিক র‍্যাপড কার্ড\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — ১-ট্যাপ মুড রেডিও"
        ),
        "hb7": (
            "<b><u>❖ সুডো ও ওনার কমান্ডস :</u></b>\n\n"
            "• <b>/clean</b> — ডিস্ক ব্যবহার দেখুন ও ক্যাশ পরিষ্কার করুন\n"
            "• <b>/logs</b> — বটের লগ ফাইল পান\n"
            "• <b>/logger [enable | disable]</b> — লগিং চালু/বন্ধ করুন\n"
            "• <b>/maintenance [enable | disable]</b> — মেইনটেন্যান্স মোড\n"
            "• <b>/speedtest</b> — সার্ভার স্পিড পরীক্ষা করুন\n"
            "• <b>/restart</b> — বট রিস্টার্ট করুন\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — গ্লোবাল ব্যান ম্যানেজমেন্ট\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — সুডো ইউজার ম্যানেজমেন্ট\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — DM বাটন লিংক সেট করুন\n"
            "• <b>/setstart [ইমোজি | স্টিকার রিপ্লাই | off | default]</b> — ৩-সেকেন্ড <code>/start</code> ইমোজি/স্টিকার পরিবর্তন করুন"
        ),
        "hb8": (
            "<b><u>❖ সক্রিয় ভয়েস / ভিডিও চ্যাট [সুডো] :</u></b>\n\n"
            "• <b>/ac</b> — সক্রিয় ভয়েস ও ভিডিও চ্যাটের সংখ্যা\n"
            "• <b>/activevoice</b> — সব সক্রিয় ভয়েস চ্যাটের তালিকা\n"
            "• <b>/activevideo</b> — সব সক্রিয় ভিডিও চ্যাটের তালিকা\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — খালি VC অটো-এন্ড টাইমার\n"
            "• <b>/autoleave [enable | disable]</b> — নিষ্ক্রিয় অ্যাসিস্ট্যান্ট অটো-লিভ"
        ),
        "hb9": (
            "<b><u>❖ শুরু ও সেটিংস :</u></b>\n\n"
            "• <b>/start</b> — বট মেনু এবং মিনি অ্যাপ খুলুন\n"
            "• <b>/help</b> — কমান্ড তালিকা ও সম্পূর্ণ গাইড (TXT + PDF) দেখুন\n"
            "• <b>/settings</b> — ইউনিফাইড গ্রুপ সেটিংস ও ১-ট্যাপ কন্ট্রোল প্যানেল\n"
            "• <b>/lang</b> — ১৪টি সম্পূর্ণ ভাষার মধ্যে পরিবর্তন করুন\n"
            "• <b>/reload</b> — গ্রুপ অ্যাডমিন ক্যাশ রিফ্রেশ করুন\n"
            "• <b>/reboot</b> — চ্যাটের জন্য বট রিবুট করুন"
        ),
        "hb10": (
            "<b><u>❖ লাইভ VC অডিও FX ও স্লিপ টাইমার :</u></b>\n\n"
            "<b>🎛 অডিও ইফেক্টস স্টুডিও (অ্যাডমিন) :</b>\n"
            "• <b>/fx</b> — লাইভ অডিও ইফেক্টস প্যানেল খুলুন\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — গানের গতি পরিবর্তন করুন (0.5x – 2.0x)\n\n"
            "<b>🌙 স্লিপ টাইমার (অ্যাডমিন) :</b>\n"
            "• <b>/sleep</b> — কুইক স্লিপ টাইমার বাটন খুলুন\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ র‍্যাপড, টপ চার্টস, ভোট-স্কিপ ও কুইজ :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD গ্রুপ মিউজিক র‍্যাপড কার্ড\n"
            "• <b>/wrapped auto on | off</b> — সাপ্তাহিক অটো-র‍্যাপড (অ্যাডমিন)\n"
            "• <b>/topsongs [all]</b> &amp; <b>/toplisteners [all]</b> — টপ চার্টস\n"
            "• <b>/voteskip [on | off]</b> — কমিউনিটি ভোট-স্কিপ\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — গ্রুপ কার্ড ও মিউজিক কন্ট্রোল\n"
            "• <b>/quiz [on | off | now]</b> &amp; <b>/qlcard [all]</b> — ডেইলি মিউজিক কুইজ ও লিডারবোর্ড"
        ),
        "hb12": (
            "<b><u>❖ মিনি অ্যাপ ও ভাষা :</u></b>\n\n"
            "<b>🎧 মিউজিক মিনি অ্যাপ :</b>\n"
            "• <b>/start</b> — মিনি অ্যাপ ও মেনু খুলুন\n"
            "• হোম ডিসকভারি, ক্লাউড প্লেলিস্ট, My Recents (10), Group Recents (15) ও শেয়ার লিংক\n"
            "• লাইভ VC শ্রোতা সংখ্যা, প্রাইভেট DM লিরিক্স, অডিও FX ও স্লিপ টাইমার\n\n"
            "<b>🌐 ভাষা :</b>\n"
            "• <b>/lang</b> — ১৪টি সম্পূর্ণ ভাষায় বট ব্যবহার করুন"
        ),
    },
    "ar": {
        "hb1": (
            "<b><u>❖ أوامر المشرفين :</u></b>\n\n"
            "• <b>/pause</b> — إيقاف التشغيل مؤقتاً\n"
            "• <b>/resume</b> — استئناف التشغيل المتوقف\n"
            "• <b>/replay</b> — إعادة تشغيل المقطع من البداية\n"
            "• <b>/skip</b> — تخطي إلى الأغنية التالية\n"
            "• <b>/stop أو /end</b> — إيقاف البث ومسح قائمة الانتظار\n"
            "• <b>/queuelimit [1-25 | off]</b> — تحديد الحد الأقصى لقائمة الانتظار لكل عضو\n"
            "• <b>/dplay [on | off]</b> — السماح أو منع تكرار الأغاني\n"
            "• <b>/seek &lt;ثواني&gt; / /seekback</b> — التقديم أو الترجيع\n"
            "• <b>/speed</b> — تغيير سرعة التشغيل (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — مؤثرات صوتية مباشرة\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — مؤقت النوم\n"
            "• <b>/loop [1-10 | off]</b> و <b>/shuffle</b> — التكرار والخلط\n"
            "• <b>/voteskip on | off</b> — تفعيل أو إيقاف التصويت للتخطي\n"
            "• <b>/wrapped auto on | off</b> — التقرير الأسبوعي التلقائي\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — إعدادات بطاقات المكالمة والموسيقى\n"
            "• <b>/reload</b> — تحديث قائمة مشرفي المجموعة"
        ),
        "hb2": (
            "<b><u>❖ المستخدمون المصرح لهم (Auth) :</u></b>\n\n"
            "• <b>/auth [معرف / رد]</b> — منح صلاحية التحكم بالموسيقى\n"
            "• <b>/unauth [معرف / رد]</b> — سحب صلاحية التحكم\n"
            "• <b>/authusers</b> — عرض قائمة المصرح لهم في المجموعة"
        ),
        "hb3": (
            "<b><u>❖ القائمة السوداء والحظر [سودو] :</u></b>\n\n"
            "• <b>/blacklistchat [معرف الدردشة]</b> — حظر مجموعة من البوت\n"
            "• <b>/whitelistchat [معرف الدردشة]</b> — رفع الحظر عن مجموعة\n"
            "• <b>/blacklistedchat</b> — عرض المجموعات المحظورة\n"
            "• <b>/block [مستخدم / رد]</b> — حظر مستخدم\n"
            "• <b>/unblock [مستخدم / رد]</b> — إلغاء حظر مستخدم\n"
            "• <b>/blocked</b> — عرض قائمة المستخدمين المحظورين"
        ),
        "hb4": (
            "<b><u>❖ الإذاعة [سودو] :</u></b>\n\n"
            "• <b>/broadcast [رسالة أو رد]</b> — فتح لوحة الإذاعة التفاعلية\n"
            "• <code>-user</code> — إرسال لجميع مستخدمي الخاص\n"
            "• <code>-group</code> — إرسال لجميع المجموعات\n"
            "• <code>-pin</code> — تثبيت الرسالة في المجموعات\n"
            "• <code>-quoted</code> / <code>-normal</code> — إعادة توجيه أو نسخة نظيفة"
        ),
        "hb5": (
            "<b><u>❖ البينج والإحصائيات :</u></b>\n\n"
            "• <b>/ping</b> — عرض سرعة استجابة البوت وحالة الخادم\n"
            "• <b>/stats</b> — عرض الإحصائيات العامة للبوت"
        ),
        "hb6": (
            "<b><u>❖ أوامر التشغيل والمستمعين :</u></b>\n\n"
            "• <b>/play &lt;اسم أو رابط أو رد&gt;</b> — تشغيل الصوت أو قائمة تشغيل في المكالمة الصوتية\n"
            "• <b>/vplay &lt;اسم أو رابط أو رد فيديو&gt;</b> — تشغيل فيديو في المكالمة\n"
            "• <b>/playforce / /vplayforce</b> — تشغيل فوري (للمشرفين)\n"
            "• <b>/playmode</b> — تغيير وضع التشغيل في المجموعة\n"
            "• <b>/queue</b> — عرض قائمة الانتظار\n"
            "• <b>/recents</b> و <b>/grouprecents</b> — آخر الأغاني المشغلة لك وللمجموعة\n"
            "• <b>/playlist [create | add | delete]</b> — إنشاء ومشاركة قوائم التشغيل السحابية\n"
            "• <b>/voteskip</b> — التصويت لتخطي الأغنية الحالية\n"
            "• <b>/topsongs</b> و <b>/toplisteners</b> — أكثر الأغاني والمستمعين\n"
            "• <b>/wrapped / /wrappedcard</b> — بطاقة ملخص الموسيقى بدقة HD\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — راديو المزاج بضغطة زر"
        ),
        "hb7": (
            "<b><u>❖ أوامر المالك والسودو :</u></b>\n\n"
            "• <b>/clean</b> — فحص المساحة وتنظيف الملفات المؤقتة\n"
            "• <b>/logs</b> — جلب سجلات البوت\n"
            "• <b>/logger [enable | disable]</b> — تفعيل/إيقاف سجل النشاط\n"
            "• <b>/maintenance [enable | disable]</b> — وضع الصيانة\n"
            "• <b>/speedtest</b> — اختبار سرعة الخادم\n"
            "• <b>/restart</b> — إعادة تشغيل البوت\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — الحظر العام\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — إدارة السودو\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — روابط أزرار البداية\n"
            "• <b>/setstart [إيموجي | رد على ملصق | off | default]</b> — تخصيص إيموجي/ملصق البداية (3 ثوانٍ)"
        ),
        "hb8": (
            "<b><u>❖ المكالمات النشطة [سودو] :</u></b>\n\n"
            "• <b>/ac</b> — عدد المكالمات الصوتية والمرئية النشطة\n"
            "• <b>/activevoice</b> — قائمة المكالمات الصوتية النشطة\n"
            "• <b>/activevideo</b> — قائمة مكالمات الفيديو النشطة\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — الإنهاء التلقائي عند خلو المكالمة\n"
            "• <b>/autoleave [enable | disable]</b> — مغادرة المساعد تلقائياً"
        ),
        "hb9": (
            "<b><u>❖ البداية والإعدادات :</u></b>\n\n"
            "• <b>/start</b> — فتح قائمة البوت والتطبيق المصغر\n"
            "• <b>/help</b> — عرض الأوامر والدليل الكامل (TXT + PDF)\n"
            "• <b>/settings</b> — إعدادات المجموعة ولوحة التحكم السريعة\n"
            "• <b>/lang</b> — تغيير لغة البوت (14 لغة كاملة)\n"
            "• <b>/reload</b> — تحديث المشرفين\n"
            "• <b>/reboot</b> — إعادة تهيئة البوت للدردشة"
        ),
        "hb10": (
            "<b><u>❖ المؤثرات الصوتية ومؤقت النوم :</u></b>\n\n"
            "<b>🎛 استوديو المؤثرات (مشرفين) :</b>\n"
            "• <b>/fx</b> — فتح لوحة المؤثرات المباشرة\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — تغيير سرعة التشغيل (0.5x – 2.0x)\n\n"
            "<b>🌙 مؤقت النوم (مشرفين) :</b>\n"
            "• <b>/sleep</b> — أزرار مؤقت النوم السريعة\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ الملخص، القوائم، التصويت والمسابقة :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — بطاقة ملخص الموسيقى HD\n"
            "• <b>/wrapped auto on | off</b> — التقرير الأسبوعي التلقائي\n"
            "• <b>/topsongs [all]</b> و <b>/toplisteners [all]</b> — الأفضل في المجموعة\n"
            "• <b>/voteskip [on | off]</b> — التصويت لتخطي الأغنية\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — بطاقات المكالمة والموسيقى\n"
            "• <b>/quiz [on | off | now]</b> و <b>/qlcard [all]</b> — مسابقة الموسيقى اليومية ولوحة الصدارة"
        ),
        "hb12": (
            "<b><u>❖ التطبيق المصغر واللغة :</u></b>\n\n"
            "<b>🎧 تطبيق الموسيقى المصغر :</b>\n"
            "• <b>/start</b> — فتح التطبيق المصغر والقائمة\n"
            "• اكتشاف الأغاني، قوائم التشغيل السحابية، آخر الأغاني والمشاركة بضغطة زر\n"
            "• كلمات الأغاني في الخاص، عداد المستمعين، المؤثرات ومؤقت النوم\n\n"
            "<b>🌐 اللغة :</b>\n"
            "• <b>/lang</b> — التبديل بين 14 لغة كاملة"
        ),
    },
    "de": {
        "hb1": (
            "<b><u>❖ Admin-Befehle :</u></b>\n\n"
            "• <b>/pause</b> — Aktuellen Stream pausieren\n"
            "• <b>/resume</b> — Pausierten Stream fortsetzen\n"
            "• <b>/replay</b> — Aktuellen Titel ab 00:00 neu starten\n"
            "• <b>/skip</b> — Zum nächsten Titel springen\n"
            "• <b>/stop oder /end</b> — Wiedergabe stoppen und Warteschlange leeren\n"
            "• <b>/queuelimit [1-25 | off]</b> — Maximale Titel pro Nutzer festlegen\n"
            "• <b>/dplay [on | off]</b> — Doppelte Titel erlauben oder sperren\n"
            "• <b>/seek &lt;Sek.&gt; / /seekback</b> — Vor- oder zurückspulen\n"
            "• <b>/speed</b> — Wiedergabegeschwindigkeit ändern (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — Live-Audioeffekte\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — Sleep-Timer einstellen\n"
            "• <b>/loop [1-10 | off]</b> &amp; <b>/shuffle</b> — Wiederholen &amp; Mischen\n"
            "• <b>/voteskip on | off</b> — Community-Vote-Skip umschalten\n"
            "• <b>/wrapped auto on | off</b> — Wöchentliches Auto-Wrapped\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Gruppen-Karten &amp; Musik-Steuerung\n"
            "• <b>/reload</b> — Admin-Cache aktualisieren"
        ),
        "hb2": (
            "<b><u>❖ Autorisierte Nutzer (Auth) :</u></b>\n\n"
            "• <b>/auth [Benutzer / Antwort]</b> — Musik-Admin-Rechte gewähren\n"
            "• <b>/unauth [Benutzer / Antwort]</b> — Rechte entfernen\n"
            "• <b>/authusers</b> — Liste der autorisierten Nutzer anzeigen"
        ),
        "hb3": (
            "<b><u>❖ Blacklist &amp; Blockieren [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [Chat-ID]</b> — Chat sperren\n"
            "• <b>/whitelistchat [Chat-ID]</b> — Sperre aufheben\n"
            "• <b>/blacklistedchat</b> — Gesperrte Chats anzeigen\n"
            "• <b>/block [Nutzer / Antwort]</b> — Nutzer blockieren\n"
            "• <b>/unblock [Nutzer / Antwort]</b> — Blockierung aufheben\n"
            "• <b>/blocked</b> — Blockierte Nutzer anzeigen"
        ),
        "hb4": (
            "<b><u>❖ Broadcast [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [Nachricht oder Antwort]</b> — Interaktives Broadcast-Menü öffnen\n"
            "• <code>-user</code> — An alle DM-Nutzer senden\n"
            "• <code>-group</code> — An alle Gruppen senden\n"
            "• <code>-pin</code> — Nachricht in Gruppen anpinnen\n"
            "• <code>-quoted</code> / <code>-normal</code> — Weitergeleitet oder saubere Kopie"
        ),
        "hb5": (
            "<b><u>❖ Ping &amp; Statistiken :</u></b>\n\n"
            "• <b>/ping</b> — Live-Ping, Laufzeit &amp; Systemstatus anzeigen\n"
            "• <b>/stats</b> — Globale Bot-Statistiken anzeigen"
        ),
        "hb6": (
            "<b><u>❖ Wiedergabe &amp; Hörer-Befehle :</u></b>\n\n"
            "• <b>/play &lt;Name, Link oder Antwort&gt;</b> — Audio, Links oder Playlists im Sprachchat abspielen\n"
            "• <b>/vplay &lt;Name, Link oder Video-Antwort&gt;</b> — Video im Videochat abspielen\n"
            "• <b>/playforce / /vplayforce</b> — Sofort abspielen (Admins)\n"
            "• <b>/playmode</b> — Wiedergabemodus ändern\n"
            "• <b>/queue</b> — Warteschlange anzeigen\n"
            "• <b>/recents</b> &amp; <b>/grouprecents</b> — Deine letzten 10 &amp; Gruppen-15 Titel\n"
            "• <b>/playlist [create | add | delete]</b> — Cloud-Playlists verwalten &amp; teilen\n"
            "• <b>/voteskip</b> — Für Überspringen abstimmen\n"
            "• <b>/topsongs</b> &amp; <b>/toplisteners</b> — Top-Songs &amp; Top-Hörer\n"
            "• <b>/wrapped / /wrappedcard</b> — HD-Musik-Wrapped-Karte\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — 1-Tap-Stimmungsradio"
        ),
        "hb7": (
            "<b><u>❖ Sudo- &amp; Besitzer-Befehle :</u></b>\n\n"
            "• <b>/clean</b> — Speicher prüfen &amp; Cache leeren\n"
            "• <b>/logs</b> — Bot-Protokolle abrufen\n"
            "• <b>/logger [enable | disable]</b> — Aktivitätsprotokoll umschalten\n"
            "• <b>/maintenance [enable | disable]</b> — Wartungsmodus\n"
            "• <b>/speedtest</b> — Server-Geschwindigkeit testen\n"
            "• <b>/restart</b> — Bot sauber neu starten\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Globale Sperren\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Sudo-Nutzer verwalten\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — Start-Button-Links setzen\n"
            "• <b>/setstart [Emoji | Sticker-Antwort | off | default]</b> — 3-Sek.-Start-Intro anpassen"
        ),
        "hb8": (
            "<b><u>❖ Aktive Sprach-/Videochats [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — Anzahl aktiver Sprach- &amp; Videochats\n"
            "• <b>/activevoice</b> — Alle aktiven Sprachchats\n"
            "• <b>/activevideo</b> — Alle aktiven Videochats\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — Auto-Ende bei leerem VC\n"
            "• <b>/autoleave [enable | disable]</b> — Auto-Leave für Assistenten"
        ),
        "hb9": (
            "<b><u>❖ Start &amp; Einstellungen :</u></b>\n\n"
            "• <b>/start</b> — Bot-Menü &amp; Mini-App öffnen\n"
            "• <b>/help</b> — Befehle &amp; vollständige Anleitung (TXT + PDF)\n"
            "• <b>/settings</b> — Gruppeneinstellungen &amp; 1-Tap-Kontrollpanel\n"
            "• <b>/lang</b> — Sprache wechseln (14 vollständige Sprachen)\n"
            "• <b>/reload</b> — Admin-Cache aktualisieren\n"
            "• <b>/reboot</b> — Bot für diesen Chat neu initialisieren"
        ),
        "hb10": (
            "<b><u>❖ Live-VC-Audio-FX &amp; Sleep-Timer :</u></b>\n\n"
            "<b>🎛 Audio-Effekt-Studio (Admins) :</b>\n"
            "• <b>/fx</b> — Live-Effektpanel öffnen\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — Wiedergabegeschwindigkeit (0.5x – 2.0x)\n\n"
            "<b>🌙 Sleep-Timer (Admins) :</b>\n"
            "• <b>/sleep</b> — Schnellauswahl-Buttons\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped, Top-Charts, Vote-Skip &amp; Quiz :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD-Gruppen-Wrapped-Karte\n"
            "• <b>/wrapped auto on | off</b> — Wöchentliches Auto-Wrapped\n"
            "• <b>/topsongs [all]</b> &amp; <b>/toplisteners [all]</b> — Ranglisten\n"
            "• <b>/voteskip [on | off]</b> — Community-Vote-Skip\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Gruppen-Karten &amp; Musik-Toggle\n"
            "• <b>/quiz [on | off | now]</b> &amp; <b>/qlcard [all]</b> — Musik-Quiz &amp; Bestenliste"
        ),
        "hb12": (
            "<b><u>❖ Mini-App &amp; Sprache :</u></b>\n\n"
            "<b>🎧 Musik-Mini-App :</b>\n"
            "• <b>/start</b> — Mini-App &amp; Hauptmenü öffnen\n"
            "• Entdecken, Cloud-Playlists, Verlauf &amp; 1-Tap-Teilen\n"
            "• Live-VC-Hörerzahl, private DM-Songtexte, FX &amp; Sleep-Timer\n\n"
            "<b>🌐 Sprache :</b>\n"
            "• <b>/lang</b> — Zwischen 14 vollständigen Sprachen wechseln"
        ),
    },
    "es": {
        "hb1": (
            "<b><u>❖ Comandos de Administrador :</u></b>\n\n"
            "• <b>/pause</b> — Pausar la reproducción actual\n"
            "• <b>/resume</b> — Reanudar la reproducción pausada\n"
            "• <b>/replay</b> — Reiniciar la canción actual desde 00:00\n"
            "• <b>/skip</b> — Saltar a la siguiente canción\n"
            "• <b>/stop o /end</b> — Detener música y vaciar la cola\n"
            "• <b>/queuelimit [1-25 | off]</b> — Límite máximo en cola por usuario\n"
            "• <b>/dplay [on | off]</b> — Permitir o bloquear canciones duplicadas\n"
            "• <b>/seek &lt;seg&gt; / /seekback</b> — Adelantar o retroceder\n"
            "• <b>/speed</b> — Cambiar velocidad de reproducción (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — Efectos de audio en vivo\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — Temporizador de apagado\n"
            "• <b>/loop [1-10 | off]</b> y <b>/shuffle</b> — Bucle y aleatorio\n"
            "• <b>/voteskip on | off</b> — Activar/desactivar voto para saltar\n"
            "• <b>/wrapped auto on | off</b> — Resumen semanal automático\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Tarjetas de VC y música\n"
            "• <b>/reload</b> — Actualizar caché de administradores"
        ),
        "hb2": (
            "<b><u>❖ Usuarios Autorizados (Auth) :</u></b>\n\n"
            "• <b>/auth [usuario / respuesta]</b> — Dar permisos de control musical\n"
            "• <b>/unauth [usuario / respuesta]</b> — Quitar permisos\n"
            "• <b>/authusers</b> — Ver lista de usuarios autorizados"
        ),
        "hb3": (
            "<b><u>❖ Lista Negra y Bloqueos [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [ID de chat]</b> — Bloquear un grupo\n"
            "• <b>/whitelistchat [ID de chat]</b> — Quitar grupo de lista negra\n"
            "• <b>/blacklistedchat</b> — Ver grupos bloqueados\n"
            "• <b>/block [usuario / respuesta]</b> — Bloquear usuario\n"
            "• <b>/unblock [usuario / respuesta]</b> — Desbloquear usuario\n"
            "• <b>/blocked</b> — Ver usuarios bloqueados"
        ),
        "hb4": (
            "<b><u>❖ Difusión / Broadcast [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [mensaje o respuesta]</b> — Abrir panel interactivo de difusión\n"
            "• <code>-user</code> — Enviar a todos los usuarios en privado\n"
            "• <code>-group</code> — Enviar a todos los grupos\n"
            "• <code>-pin</code> — Fijar mensaje en grupos\n"
            "• <code>-quoted</code> / <code>-normal</code> — Reenviado citado o copia limpia"
        ),
        "hb5": (
            "<b><u>❖ Ping y Estadísticas :</u></b>\n\n"
            "• <b>/ping</b> — Ver latencia en vivo y estado del sistema\n"
            "• <b>/stats</b> — Ver estadísticas globales del bot"
        ),
        "hb6": (
            "<b><u>❖ Comandos de Reproducción :</u></b>\n\n"
            "• <b>/play &lt;nombre, enlace o respuesta&gt;</b> — Reproducir audio, enlace o playlist en VC\n"
            "• <b>/vplay &lt;nombre, enlace o video&gt;</b> — Reproducir video en VC\n"
            "• <b>/playforce / /vplayforce</b> — Reproducir inmediatamente (admins)\n"
            "• <b>/playmode</b> — Cambiar modo de reproducción del grupo\n"
            "• <b>/queue</b> — Ver canciones en cola\n"
            "• <b>/recents</b> y <b>/grouprecents</b> — Tus últimas 10 y las últimas 15 del grupo\n"
            "• <b>/playlist [create | add | delete]</b> — Crear y compartir playlists en la nube\n"
            "• <b>/voteskip</b> — Votar para saltar la canción actual\n"
            "• <b>/topsongs</b> y <b>/toplisteners</b> — Mejores canciones y oyentes\n"
            "• <b>/wrapped / /wrappedcard</b> — Tarjeta HD Music Wrapped del grupo\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — Radio por estado de ánimo"
        ),
        "hb7": (
            "<b><u>❖ Comandos de Propietario y Sudo :</u></b>\n\n"
            "• <b>/clean</b> — Ver almacenamiento y limpiar caché\n"
            "• <b>/logs</b> — Obtener registros del bot\n"
            "• <b>/logger [enable | disable]</b> — Activar/desactivar registro\n"
            "• <b>/maintenance [enable | disable]</b> — Modo mantenimiento\n"
            "• <b>/speedtest</b> — Probar velocidad del servidor\n"
            "• <b>/restart</b> — Reiniciar el bot limpiamente\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Baneos globales\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Gestionar usuarios sudo\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — Enlaces de botones de inicio\n"
            "• <b>/setstart [emoji | responder sticker | off | default]</b> — Configurar intro de 3s en <code>/start</code>"
        ),
        "hb8": (
            "<b><u>❖ Chats de Voz / Video Activos [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — Conteo rápido de VC activos\n"
            "• <b>/activevoice</b> — Listar chats de voz activos\n"
            "• <b>/activevideo</b> — Listar videochats activos\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — Auto-fin si el VC queda vacío\n"
            "• <b>/autoleave [enable | disable]</b> — Salida automática del asistente"
        ),
        "hb9": (
            "<b><u>❖ Inicio y Configuración :</u></b>\n\n"
            "• <b>/start</b> — Abrir menú principal y Mini App\n"
            "• <b>/help</b> — Ver comandos y guía completa (TXT + PDF)\n"
            "• <b>/settings</b> — Ajustes del grupo y panel rápido\n"
            "• <b>/lang</b> — Cambiar idioma (14 idiomas completos)\n"
            "• <b>/reload</b> — Actualizar administradores\n"
            "• <b>/reboot</b> — Reiniciar sesión del bot en este chat"
        ),
        "hb10": (
            "<b><u>❖ Audio FX en Vivo y Temporizador :</u></b>\n\n"
            "<b>🎛 Estudio de Efectos (Admins) :</b>\n"
            "• <b>/fx</b> — Abrir panel de efectos en vivo\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — Velocidad de reproducción (0.5x – 2.0x)\n\n"
            "<b>🌙 Temporizador de Sueño (Admins) :</b>\n"
            "• <b>/sleep</b> — Botones rápidos de temporizador\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped, Rankings, Vote-Skip y Quiz :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — Tarjeta HD Wrapped del grupo\n"
            "• <b>/wrapped auto on | off</b> — Resumen semanal automático\n"
            "• <b>/topsongs [all]</b> y <b>/toplisteners [all]</b> — Rankings del grupo\n"
            "• <b>/voteskip [on | off]</b> — Voto comunitario para saltar\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Tarjetas de VC y música\n"
            "• <b>/quiz [on | off | now]</b> y <b>/qlcard [all]</b> — Quiz musical diario y ranking"
        ),
        "hb12": (
            "<b><u>❖ Mini App e Idioma :</u></b>\n\n"
            "<b>🎧 Mini App de Música :</b>\n"
            "• <b>/start</b> — Abrir Mini App y menú\n"
            "• Descubrimiento, playlists en la nube, recientes y compartir en 1 toque\n"
            "• Letras en privado, oyentes en vivo, FX y temporizador\n\n"
            "<b>🌐 Idioma :</b>\n"
            "• <b>/lang</b> — Cambia entre 14 idiomas completos"
        ),
    },
    "fr": {
        "hb1": (
            "<b><u>❖ Commandes Admin :</u></b>\n\n"
            "• <b>/pause</b> — Mettre la lecture en pause\n"
            "• <b>/resume</b> — Reprendre la lecture\n"
            "• <b>/replay</b> — Redémarrer le titre depuis 00:00\n"
            "• <b>/skip</b> — Passer au titre suivant\n"
            "• <b>/stop ou /end</b> — Arrêter et vider la file d'attente\n"
            "• <b>/queuelimit [1-25 | off]</b> — Limite de titres en file par membre\n"
            "• <b>/dplay [on | off]</b> — Autoriser ou bloquer les doublons\n"
            "• <b>/seek &lt;sec&gt; / /seekback</b> — Avancer ou reculer\n"
            "• <b>/speed</b> — Vitesse de lecture (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — Effets audio en direct\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — Minuteur de veille\n"
            "• <b>/loop [1-10 | off]</b> &amp; <b>/shuffle</b> — Boucle &amp; aléatoire\n"
            "• <b>/voteskip on | off</b> — Activer/désactiver le vote de saut\n"
            "• <b>/wrapped auto on | off</b> — Résumé hebdomadaire automatique\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Cartes VC &amp; musique\n"
            "• <b>/reload</b> — Rafraîchir le cache des admins"
        ),
        "hb2": (
            "<b><u>❖ Utilisateurs Autorisés (Auth) :</u></b>\n\n"
            "• <b>/auth [utilisateur / réponse]</b> — Donner les droits musicaux\n"
            "• <b>/unauth [utilisateur / réponse]</b> — Retirer les droits\n"
            "• <b>/authusers</b> — Liste des utilisateurs autorisés"
        ),
        "hb3": (
            "<b><u>❖ Liste Noire &amp; Blocage [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [ID du chat]</b> — Mettre un groupe en liste noire\n"
            "• <b>/whitelistchat [ID du chat]</b> — Retirer de la liste noire\n"
            "• <b>/blacklistedchat</b> — Voir les groupes bloqués\n"
            "• <b>/block [utilisateur / réponse]</b> — Bloquer un utilisateur\n"
            "• <b>/unblock [utilisateur / réponse]</b> — Débloquer un utilisateur\n"
            "• <b>/blocked</b> — Voir les utilisateurs bloqués"
        ),
        "hb4": (
            "<b><u>❖ Diffusion / Broadcast [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [message ou réponse]</b> — Ouvrir le panneau de diffusion\n"
            "• <code>-user</code> — Diffuser à tous les utilisateurs privés\n"
            "• <code>-group</code> — Diffuser à tous les groupes\n"
            "• <code>-pin</code> — Épingler le message dans les groupes\n"
            "• <code>-quoted</code> / <code>-normal</code> — Transfert cité ou copie propre"
        ),
        "hb5": (
            "<b><u>❖ Ping &amp; Statistiques :</u></b>\n\n"
            "• <b>/ping</b> — Voir le ping en direct et l'état du serveur\n"
            "• <b>/stats</b> — Statistiques globales du bot"
        ),
        "hb6": (
            "<b><u>❖ Lecture &amp; Auditeurs :</u></b>\n\n"
            "• <b>/play &lt;titre, lien ou réponse&gt;</b> — Lire audio, lien ou playlist en salon vocal\n"
            "• <b>/vplay &lt;titre, lien ou vidéo&gt;</b> — Lire une vidéo en salon vocal\n"
            "• <b>/playforce / /vplayforce</b> — Lecture immédiate (admins)\n"
            "• <b>/playmode</b> — Changer le mode de lecture du groupe\n"
            "• <b>/queue</b> — Voir la file d'attente\n"
            "• <b>/recents</b> &amp; <b>/grouprecents</b> — Vos 10 derniers titres &amp; 15 du groupe\n"
            "• <b>/playlist [create | add | delete]</b> — Playlists cloud partageables\n"
            "• <b>/voteskip</b> — Voter pour passer la piste\n"
            "• <b>/topsongs</b> &amp; <b>/toplisteners</b> — Top titres et auditeurs\n"
            "• <b>/wrapped / /wrappedcard</b> — Carte HD Music Wrapped du groupe\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — Radio d'ambiance en 1 clic"
        ),
        "hb7": (
            "<b><u>❖ Commandes Propriétaire &amp; Sudo :</u></b>\n\n"
            "• <b>/clean</b> — Vérifier le disque et nettoyer le cache\n"
            "• <b>/logs</b> — Récupérer les journaux du bot\n"
            "• <b>/logger [enable | disable]</b> — Journalisation d'activité\n"
            "• <b>/maintenance [enable | disable]</b> — Mode maintenance\n"
            "• <b>/speedtest</b> — Test de vitesse du serveur\n"
            "• <b>/restart</b> — Redémarrer le bot\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Bannissements globaux\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Gérer les sudos\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — Liens des boutons /start\n"
            "• <b>/setstart [émoji | répondre sticker | off | default]</b> — Intro 3s sur <code>/start</code>"
        ),
        "hb8": (
            "<b><u>❖ Salons Vocaux / Vidéo Actifs [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — Nombre de salons actifs\n"
            "• <b>/activevoice</b> — Liste des salons vocaux actifs\n"
            "• <b>/activevideo</b> — Liste des salons vidéo actifs\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — Arrêt auto si salon vide\n"
            "• <b>/autoleave [enable | disable]</b> — Départ auto de l'assistant"
        ),
        "hb9": (
            "<b><u>❖ Démarrage &amp; Paramètres :</u></b>\n\n"
            "• <b>/start</b> — Ouvrir le menu et la Mini App\n"
            "• <b>/help</b> — Aide &amp; guide complet (TXT + PDF)\n"
            "• <b>/settings</b> — Paramètres unifiés du groupe\n"
            "• <b>/lang</b> — Changer de langue (14 langues complètes)\n"
            "• <b>/reload</b> — Rafraîchir les admins\n"
            "• <b>/reboot</b> — Réinitialiser le bot pour ce chat"
        ),
        "hb10": (
            "<b><u>❖ Audio FX en Direct &amp; Minuteur :</u></b>\n\n"
            "<b>🎛 Studio d'Effets (Admins) :</b>\n"
            "• <b>/fx</b> — Ouvrir le panneau d'effets audio\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — Vitesse de lecture (0.5x – 2.0x)\n\n"
            "<b>🌙 Minuteur de Veille (Admins) :</b>\n"
            "• <b>/sleep</b> — Boutons rapides du minuteur\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped, Classements, Vote-Skip &amp; Quiz :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — Carte HD Wrapped du groupe\n"
            "• <b>/wrapped auto on | off</b> — Wrapped hebdomadaire auto\n"
            "• <b>/topsongs [all]</b> &amp; <b>/toplisteners [all]</b> — Classements\n"
            "• <b>/voteskip [on | off]</b> — Vote communautaire\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Cartes VC &amp; musique\n"
            "• <b>/quiz [on | off | now]</b> &amp; <b>/qlcard [all]</b> — Quiz musical quotidien &amp; classement"
        ),
        "hb12": (
            "<b><u>❖ Mini App &amp; Langue :</u></b>\n\n"
            "<b>🎧 Mini App Musique :</b>\n"
            "• <b>/start</b> — Lancer la Mini App et le menu\n"
            "• Découverte, playlists cloud, historiques &amp; partage en 1 clic\n"
            "• Paroles en privé, auditeurs en direct, FX &amp; minuteur\n\n"
            "<b>🌐 Langue :</b>\n"
            "• <b>/lang</b> — Choisissez parmi 14 langues complètes"
        ),
    },
    "ja": {
        "hb1": (
            "<b><u>❖ 管理者コマンド :</u></b>\n\n"
            "• <b>/pause</b> — 再生中の曲を一時停止\n"
            "• <b>/resume</b> — 一時停止中の曲を再開\n"
            "• <b>/replay</b> — 現在の曲を最初から再生\n"
            "• <b>/skip</b> — 次の曲へスキップ\n"
            "• <b>/stop または /end</b> — 再生を停止してキューを消去\n"
            "• <b>/queuelimit [1-25 | off]</b> — 1人あたりの最大キュー数\n"
            "• <b>/dplay [on | off]</b> — 重複曲の追加を許可/禁止\n"
            "• <b>/seek &lt;秒&gt; / /seekback</b> — 早送り/巻き戻し\n"
            "• <b>/speed</b> — 再生速度を変更 (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — ライブ音響エフェクト\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — スリープタイマー\n"
            "• <b>/loop [1-10 | off]</b>・<b>/shuffle</b> — ループ＆シャッフル\n"
            "• <b>/voteskip on | off</b> — 投票スキップの切替\n"
            "• <b>/wrapped auto on | off</b> — 週間自動ラップ\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — VCカード＆音楽設定\n"
            "• <b>/reload</b> — 管理者キャッシュを更新"
        ),
        "hb2": (
            "<b><u>❖ 認証ユーザー (Auth) :</u></b>\n\n"
            "• <b>/auth [ユーザー / 返信]</b> — 音楽管理権限を付与\n"
            "• <b>/unauth [ユーザー / 返信]</b> — 権限を削除\n"
            "• <b>/authusers</b> — 認証ユーザー一覧を表示"
        ),
        "hb3": (
            "<b><u>❖ ブラックリスト＆ブロック [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [チャットID]</b> — チャットを禁止\n"
            "• <b>/whitelistchat [チャットID]</b> — 禁止を解除\n"
            "• <b>/blacklistedchat</b> — 禁止チャット一覧\n"
            "• <b>/block [ユーザー / 返信]</b> — ユーザーをブロック\n"
            "• <b>/unblock [ユーザー / 返信]</b> — ブロック解除\n"
            "• <b>/blocked</b> — ブロック済み一覧"
        ),
        "hb4": (
            "<b><u>❖ ブロードキャスト [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [メッセージまたは返信]</b> — 配信パネルを開く\n"
            "• <code>-user</code> — 全DMユーザーに配信\n"
            "• <code>-group</code> — 全グループに配信\n"
            "• <code>-pin</code> — グループで固定表示\n"
            "• <code>-quoted</code> / <code>-normal</code> — 転送またはコピー配信"
        ),
        "hb5": (
            "<b><u>❖ Ping ＆ 統計 :</u></b>\n\n"
            "• <b>/ping</b> — 応答速度・稼働時間・システム状態を表示\n"
            "• <b>/stats</b> — ボット全体の統計を表示"
        ),
        "hb6": (
            "<b><u>❖ 再生＆リスナーコマンド :</u></b>\n\n"
            "• <b>/play &lt;曲名・URL・返信&gt;</b> — ボイスチャットで音楽やプレイリストを再生\n"
            "• <b>/vplay &lt;曲名・URL・動画返信&gt;</b> — ビデオチャットで動画を再生\n"
            "• <b>/playforce / /vplayforce</b> — 即時割り込み再生 (管理者)\n"
            "• <b>/playmode</b> — グループ再生モード変更\n"
            "• <b>/queue</b> — 再生待ちキューを表示\n"
            "• <b>/recents</b>・<b>/grouprecents</b> — 個人/グループの再生履歴\n"
            "• <b>/playlist [create | add | delete]</b> — クラウドプレイリスト作成＆共有\n"
            "• <b>/voteskip</b> — 曲のスキップに投票\n"
            "• <b>/topsongs</b>・<b>/toplisteners</b> — 人気曲＆トップリスナー\n"
            "• <b>/wrapped / /wrappedcard</b> — HDミュージックラップカード生成\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — ワンタップ気分ラジオ"
        ),
        "hb7": (
            "<b><u>❖ オーナー＆Sudoコマンド :</u></b>\n\n"
            "• <b>/clean</b> — 容量確認＆キャッシュ削除\n"
            "• <b>/logs</b> — 実行ログを取得\n"
            "• <b>/logger [enable | disable]</b> — ログ記録の切替\n"
            "• <b>/maintenance [enable | disable]</b> — メンテナンスモード\n"
            "• <b>/speedtest</b> — サーバー回線速度テスト\n"
            "• <b>/restart</b> — ボットを再起動\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — グローバルBAN管理\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Sudo管理\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — スタートボタンリンク設定\n"
            "• <b>/setstart [絵文字 | スタンプ返信 | off | default]</b> — <code>/start</code> 3秒演出の設定"
        ),
        "hb8": (
            "<b><u>❖ アクティブ通話 [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — アクティブな通話数を表示\n"
            "• <b>/activevoice</b> — アクティブなボイスチャット一覧\n"
            "• <b>/activevideo</b> — アクティブなビデオチャット一覧\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — 無人時自動終了\n"
            "• <b>/autoleave [enable | disable]</b> — アシスタント自動退出"
        ),
        "hb9": (
            "<b><u>❖ スタート＆設定 :</u></b>\n\n"
            "• <b>/start</b> — メニューとミニアプリを開く\n"
            "• <b>/help</b> — コマンド一覧と完全ガイド (TXT + PDF)\n"
            "• <b>/settings</b> — グループ設定＆ワンタップ管理パネル\n"
            "• <b>/lang</b> — 言語を切り替え (全14言語対応)\n"
            "• <b>/reload</b> — 管理者キャッシュ更新\n"
            "• <b>/reboot</b> — このチャットでボットをリセット"
        ),
        "hb10": (
            "<b><u>❖ ライブ音響FX＆スリープタイマー :</u></b>\n\n"
            "<b>🎛 オーディオFXスタジオ (管理者) :</b>\n"
            "• <b>/fx</b> — エフェクトパネルを開く\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — 再生速度 (0.5x – 2.0x)\n\n"
            "<b>🌙 スリープタイマー (管理者) :</b>\n"
            "• <b>/sleep</b> — クイックタイマーボタン\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ ラップ・ランキング・投票スキップ・クイズ :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HDミュージックラップカード\n"
            "• <b>/wrapped auto on | off</b> — 週間自動ラップ\n"
            "• <b>/topsongs [all]</b>・<b>/toplisteners [all]</b> — グループランキング\n"
            "• <b>/voteskip [on | off]</b> — 投票スキップ\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — VCカード＆音楽設定\n"
            "• <b>/quiz [on | off | now]</b>・<b>/qlcard [all]</b> — 音楽クイズ＆順位表"
        ),
        "hb12": (
            "<b><u>❖ ミニアプリ＆言語 :</u></b>\n\n"
            "<b>🎧 ミュージックミニアプリ :</b>\n"
            "• <b>/start</b> — ミニアプリとメニューを起動\n"
            "• トレンド発見・クラウドプレイリスト・履歴・ワンタップ共有\n"
            "• DM歌詞表示・VCリスナー数・FX＆スリープタイマー\n\n"
            "<b>🌐 言語 :</b>\n"
            "• <b>/lang</b> — 全14言語から選択可能"
        ),
    },
    "my": {
        "hb1": (
            "<b><u>❖ အက်ဒမင် ကွန်မန်းများ :</u></b>\n\n"
            "• <b>/pause</b> — ဖွင့်နေသောသီချင်းကို ခေတ္တရပ်ရန်\n"
            "• <b>/resume</b> — ရပ်ထားသောသီချင်းကို ပြန်ဖွင့်ရန်\n"
            "• <b>/replay</b> — လက်ရှိသီချင်းကို အစမှပြန်ဖွင့်ရန်\n"
            "• <b>/skip</b> — နောက်သီချင်းသို့ ကျော်ရန်\n"
            "• <b>/stop သို့ /end</b> — သီချင်းရပ်ပြီး တန်းစီစာရင်းရှင်းရန်\n"
            "• <b>/queuelimit [1-25 | off]</b> — လူတစ်ဦးလျှင် အများဆုံးတန်းစီနိုင်သောအရေအတွက်\n"
            "• <b>/dplay [on | off]</b> — တူညီသောသီချင်း ထပ်ထည့်ခွင့် ဖွင့်/ပိတ်\n"
            "• <b>/seek &lt;စက္ကန့်&gt; / /seekback</b> — ရှေ့တိုး/နောက်ဆုတ်\n"
            "• <b>/speed</b> — ဖွင့်နှုန်းပြောင်းရန် (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — တိုက်ရိုက် အသံအထူးပြုလုပ်ချက်များ\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — အိပ်ချိန်သတ်မှတ်စက်\n"
            "• <b>/loop [1-10 | off]</b> နှင့် <b>/shuffle</b> — ထပ်ဖွင့်နှင့် ရောမွှေ\n"
            "• <b>/voteskip on | off</b> — မဲပေးကျော်စနစ် ဖွင့်/ပိတ်\n"
            "• <b>/wrapped auto on | off</b> — အပတ်စဉ် အလိုအလျောက် Wrapped\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — VC ကတ်နှင့် ဂီတထိန်းချုပ်မှု\n"
            "• <b>/reload</b> — အက်ဒမင်စာရင်း ပြန်လည်စစ်ဆေးရန်"
        ),
        "hb2": (
            "<b><u>❖ ခွင့်ပြုထားသူများ (Auth) :</u></b>\n\n"
            "• <b>/auth [အသုံးပြုသူ / Reply]</b> — ဂီတထိန်းချုပ်ခွင့်ပေးရန်\n"
            "• <b>/unauth [အသုံးပြုသူ / Reply]</b> — ခွင့်ပြုချက်ရုပ်သိမ်းရန်\n"
            "• <b>/authusers</b> — ခွင့်ပြုထားသူများစာရင်း ကြည့်ရန်"
        ),
        "hb3": (
            "<b><u>❖ ပိတ်ပင်စာရင်း [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [Chat ID]</b> — ဂရုကိုပိတ်ပင်ရန်\n"
            "• <b>/whitelistchat [Chat ID]</b> — ပိတ်ပင်မှုဖြုတ်ရန်\n"
            "• <b>/blacklistedchat</b> — ပိတ်ပင်ထားသောဂရုများ\n"
            "• <b>/block [အသုံးပြုသူ / Reply]</b> — အသုံးပြုသူပိတ်ရန်\n"
            "• <b>/unblock [အသုံးပြုသူ / Reply]</b> — ပြန်ဖွင့်ရန်\n"
            "• <b>/blocked</b> — ပိတ်ထားသူများစာရင်း"
        ),
        "hb4": (
            "<b><u>❖ ကြေညာချက်ပို့ရန် [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [စာသား သို့ Reply]</b> — ကြေညာချက်ပို့ရန် မီနူးဖွင့်မည်\n"
            "• <code>-user</code> — DM အသုံးပြုသူအားလုံးထံ\n"
            "• <code>-group</code> — ဂရုအားလုံးထံ\n"
            "• <code>-pin</code> — ဂရုများတွင် Pin လုပ်ရန်\n"
            "• <code>-quoted</code> / <code>-normal</code> — Forward သို့ ရိုးရိုးကော်ပီ"
        ),
        "hb5": (
            "<b><u>❖ Ping နှင့် စာရင်းအင်းများ :</u></b>\n\n"
            "• <b>/ping</b> — ဘော့၏ အမြန်နှုန်းနှင့် စနစ်အခြေအနေ\n"
            "• <b>/stats</b> — ဘော့စုစုပေါင်း စာရင်းအင်းများ"
        ),
        "hb6": (
            "<b><u>❖ သီချင်းဖွင့်ခြင်းနှင့် နားထောင်သူ ကွန်မန်းများ :</u></b>\n\n"
            "• <b>/play &lt;သီချင်းအမည်၊ လင့်ခ် သို့ Reply&gt;</b> — VC တွင် သီချင်း သို့ Playlist ဖွင့်ရန်\n"
            "• <b>/vplay &lt;အမည်၊ လင့်ခ် သို့ ဗီဒီယို&gt;</b> — VC တွင် ဗီဒီယိုဖွင့်ရန်\n"
            "• <b>/playforce / /vplayforce</b> — ချက်ချင်းကျော်ဖွင့်ရန် (အက်ဒမင်)\n"
            "• <b>/playmode</b> — ဖွင့်ပုံစနစ်ပြောင်းရန်\n"
            "• <b>/queue</b> — တန်းစီထားသောသီချင်းများ ကြည့်ရန်\n"
            "• <b>/recents</b> နှင့် <b>/grouprecents</b> — မကြာသေးမီက သီချင်းစာရင်း\n"
            "• <b>/playlist [create | add | delete]</b> — Cloud Playlist ဖန်တီးမျှဝေရန်\n"
            "• <b>/voteskip</b> — သီချင်းကျော်ရန် မဲပေးမည်\n"
            "• <b>/topsongs</b> နှင့် <b>/toplisteners</b> — အကြိုက်ဆုံးသီချင်းနှင့် နားထောင်သူများ\n"
            "• <b>/wrapped / /wrappedcard</b> — HD ဂီတ Wrapped ကတ်\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — တစ်ချက်နှိပ် Mood ရေဒီယို"
        ),
        "hb7": (
            "<b><u>❖ ပိုင်ရှင်နှင့် Sudo ကွန်မန်းများ :</u></b>\n\n"
            "• <b>/clean</b> — သိုလှောင်မှုစစ်ပြီး Cache ရှင်းရန်\n"
            "• <b>/logs</b> — ဘော့မှတ်တမ်းများ ရယူရန်\n"
            "• <b>/logger [enable | disable]</b> — မှတ်တမ်းတင်စနစ် ဖွင့်/ပိတ်\n"
            "• <b>/maintenance [enable | disable]</b> — ပြုပြင်ထိန်းသိမ်းမှုမုဒ်\n"
            "• <b>/speedtest</b> — ဆာဗာအင်တာနက်အမြန်နှုန်း စစ်ရန်\n"
            "• <b>/restart</b> — ဘော့ကို ပြန်လည်စတင်ရန်\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Global Ban စီမံခန့်ခွဲမှု\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Sudo အသုံးပြုသူ စီမံမှု\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — စတင်ခလုတ်လင့်ခ်များ\n"
            "• <b>/setstart [Emoji | Sticker Reply | off | default]</b> — ၃ စက္ကန့် <code>/start</code> Intro ပြောင်းရန်"
        ),
        "hb8": (
            "<b><u>❖ ဖွင့်ထားသော VC များ [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — ဖွင့်ထားသော VC အရေအတွက်\n"
            "• <b>/activevoice</b> — ဖွင့်ထားသော အသံခန်းများ\n"
            "• <b>/activevideo</b> — ဖွင့်ထားသော ဗီဒီယိုခန်းများ\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — လူမရှိလျှင် အလိုအလျောက်ပိတ်ရန်\n"
            "• <b>/autoleave [enable | disable]</b> — လက်ထောက် အလိုအလျောက်ထွက်ရန်"
        ),
        "hb9": (
            "<b><u>❖ စတင်ခြင်းနှင့် ဆက်တင်များ :</u></b>\n\n"
            "• <b>/start</b> — ဘော့မီနူးနှင့် Mini App ဖွင့်ရန်\n"
            "• <b>/help</b> — ကွန်မန်းများနှင့် လမ်းညွှန်အပြည့်အစုံ (TXT + PDF)\n"
            "• <b>/settings</b> — ဂရုဆက်တင်နှင့် တစ်ချက်နှိပ်ထိန်းချုပ်ခလုတ်များ\n"
            "• <b>/lang</b> — ဘာသာစကားပြောင်းရန် (၁၄ ဘာသာအပြည့်)\n"
            "• <b>/reload</b> — အက်ဒမင်စာရင်းပြန်တင်ရန်\n"
            "• <b>/reboot</b> — ဤချတ်အတွက် ဘော့ပြန်စရန်"
        ),
        "hb10": (
            "<b><u>❖ တိုက်ရိုက် VC Audio FX နှင့် Sleep Timer :</u></b>\n\n"
            "<b>🎛 အသံအထူးပြုလုပ်ချက်များ (အက်ဒမင်) :</b>\n"
            "• <b>/fx</b> — FX ထိန်းချုပ်ခလုတ်ဖွင့်ရန်\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — အမြန်နှုန်း (0.5x – 2.0x)\n\n"
            "<b>🌙 အိပ်ချိန်သတ်မှတ်စက် (အက်ဒမင်) :</b>\n"
            "• <b>/sleep</b> — အမြန်ရွေးခလုတ်များ\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped၊ ဇယားများ၊ မဲပေးကျော်နှင့် Quiz :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD ဂီတ Wrapped ကတ်\n"
            "• <b>/wrapped auto on | off</b> — အပတ်စဉ် အလိုအလျောက် Wrapped\n"
            "• <b>/topsongs [all]</b> နှင့် <b>/toplisteners [all]</b> — ထိပ်တန်းစာရင်းများ\n"
            "• <b>/voteskip [on | off]</b> — မဲပေးကျော်စနစ်\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — VC ကတ်နှင့် ဂီတ\n"
            "• <b>/quiz [on | off | now]</b> နှင့် <b>/qlcard [all]</b> — နေ့စဉ်ဂီတ Quiz နှင့် အမှတ်ဇယား"
        ),
        "hb12": (
            "<b><u>❖ Mini App နှင့် ဘာသာစကား :</u></b>\n\n"
            "<b>🎧 ဂီတ Mini App :</b>\n"
            "• <b>/start</b> — Mini App နှင့် မီနူးဖွင့်ရန်\n"
            "• သီချင်းရှာဖွေမှု၊ Cloud Playlist၊ မှတ်တမ်းနှင့် မျှဝေမှု\n"
            "• DM စာသား၊ VC နားထောင်သူအရေအတွက်၊ FX နှင့် Sleep Timer\n\n"
            "<b>🌐 ဘာသာစကား :</b>\n"
            "• <b>/lang</b> — ဘာသာစကား ၁၄ မျိုးအနက် ရွေးချယ်ပါ"
        ),
    },
    "pa": {
        "hb1": (
            "<b><u>❖ ਐਡਮਿਨ ਕਮਾਂਡਾਂ :</u></b>\n\n"
            "• <b>/pause</b> — ਚੱਲ ਰਹੇ ਗੀਤ ਨੂੰ ਰੋਕੋ\n"
            "• <b>/resume</b> — ਰੁਕੇ ਹੋਏ ਗੀਤ ਨੂੰ ਮੁੜ ਚਲਾਓ\n"
            "• <b>/replay</b> — ਮੌਜੂਦਾ ਗੀਤ ਨੂੰ 00:00 ਤੋਂ ਮੁੜ ਚਲਾਓ\n"
            "• <b>/skip</b> — ਅਗਲੇ ਗੀਤ 'ਤੇ ਜਾਓ\n"
            "• <b>/stop ਜਾਂ /end</b> — ਸੰਗੀਤ ਬੰਦ ਕਰੋ ਤੇ ਕਤਾਰ ਸਾਫ਼ ਕਰੋ\n"
            "• <b>/queuelimit [1-25 | off]</b> — ਪ੍ਰਤੀ ਯੂਜ਼ਰ ਵੱਧ ਤੋਂ ਵੱਧ ਕਤਾਰ ਸੀਮਾ\n"
            "• <b>/dplay [on | off]</b> — ਡੁਪਲੀਕੇਟ ਗੀਤ ਚਾਲੂ/ਬੰਦ ਕਰੋ\n"
            "• <b>/seek &lt;ਸਕਿੰਟ&gt; / /seekback</b> — ਗੀਤ ਅੱਗੇ/ਪਿੱਛੇ ਕਰੋ\n"
            "• <b>/speed</b> — ਸਪੀਡ ਬਦਲੋ (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — ਲਾਈਵ ਆਡੀਓ ਇਫੈਕਟਸ\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — ਸਲੀਪ ਟਾਈਮਰ\n"
            "• <b>/loop [1-10 | off]</b> ਅਤੇ <b>/shuffle</b> — ਲੂਪ ਤੇ ਸ਼ਫਲ\n"
            "• <b>/voteskip on | off</b> — ਵੋਟ-ਸਕਿਪ ਚਾਲੂ/ਬੰਦ ਕਰੋ\n"
            "• <b>/wrapped auto on | off</b> — ਹਫ਼ਤਾਵਾਰੀ ਆਟੋ-ਰੈਪਡ\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — ਗਰੁੱਪ ਕਾਰਡ ਤੇ ਸੰਗੀਤ ਕੰਟਰੋਲ\n"
            "• <b>/reload</b> — ਐਡਮਿਨ ਕੈਸ਼ ਰਿਫਰੈਸ਼ ਕਰੋ"
        ),
        "hb2": (
            "<b><u>❖ ਅਧਿਕਾਰਤ ਯੂਜ਼ਰ (Auth) :</u></b>\n\n"
            "• <b>/auth [ਯੂਜ਼ਰ / ਰਿਪਲਾਈ]</b> — ਸੰਗੀਤ ਐਡਮਿਨ ਅਧਿਕਾਰ ਦਿਓ\n"
            "• <b>/unauth [ਯੂਜ਼ਰ / ਰਿਪਲਾਈ]</b> — ਅਧਿਕਾਰ ਹਟਾਓ\n"
            "• <b>/authusers</b> — ਅਧਿਕਾਰਤ ਯੂਜ਼ਰਾਂ ਦੀ ਸੂਚੀ"
        ),
        "hb3": (
            "<b><u>❖ ਬਲੈਕਲਿਸਟ ਤੇ ਬਲਾਕ [ਸੂਡੋ] :</u></b>\n\n"
            "• <b>/blacklistchat [ਚੈਟ ID]</b> — ਗਰੁੱਪ ਨੂੰ ਬਲੈਕਲਿਸਟ ਕਰੋ\n"
            "• <b>/whitelistchat [ਚੈਟ ID]</b> — ਬਲੈਕਲਿਸਟ ਤੋਂ ਹਟਾਓ\n"
            "• <b>/blacklistedchat</b> — ਬਲੈਕਲਿਸਟ ਗਰੁੱਪਾਂ ਦੀ ਸੂਚੀ\n"
            "• <b>/block [ਯੂਜ਼ਰ / ਰਿਪਲਾਈ]</b> — ਯੂਜ਼ਰ ਬਲਾਕ ਕਰੋ\n"
            "• <b>/unblock [ਯੂਜ਼ਰ / ਰਿਪਲਾਈ]</b> — ਅਨਬਲਾਕ ਕਰੋ\n"
            "• <b>/blocked</b> — ਬਲਾਕ ਕੀਤੇ ਯੂਜ਼ਰਾਂ ਦੀ ਸੂਚੀ"
        ),
        "hb4": (
            "<b><u>❖ ਬ੍ਰੌਡਕਾਸਟ [ਸੂਡੋ] :</u></b>\n\n"
            "• <b>/broadcast [ਸੁਨੇਹਾ ਜਾਂ ਰਿਪਲਾਈ]</b> — ਬ੍ਰੌਡਕਾਸਟ ਪੈਨਲ ਖੋਲ੍ਹੋ\n"
            "• <code>-user</code> — ਸਾਰੇ DM ਯੂਜ਼ਰਾਂ ਨੂੰ ਭੇਜੋ\n"
            "• <code>-group</code> — ਸਾਰੇ ਗਰੁੱਪਾਂ ਵਿੱਚ ਭੇਜੋ\n"
            "• <code>-pin</code> — ਗਰੁੱਪਾਂ ਵਿੱਚ ਪਿੰਨ ਕਰੋ\n"
            "• <code>-quoted</code> / <code>-normal</code> — ਫਾਰਵਰਡ ਜਾਂ ਸਾਦਾ ਕਾਪੀ"
        ),
        "hb5": (
            "<b><u>❖ ਪਿੰਗ ਤੇ ਅੰਕੜੇ :</u></b>\n\n"
            "• <b>/ping</b> — ਬੋਟ ਦਾ ਲਾਈਵ ਪਿੰਗ ਤੇ ਸਿਸਟਮ ਸਥਿਤੀ\n"
            "• <b>/stats</b> — ਬੋਟ ਦੇ ਗਲੋਬਲ ਅੰਕੜੇ ਦੇਖੋ"
        ),
        "hb6": (
            "<b><u>❖ ਪਲੇਅ ਤੇ ਸਰੋਤਾ ਕਮਾਂਡਾਂ :</u></b>\n\n"
            "• <b>/play &lt;ਗੀਤ, ਲਿੰਕ ਜਾਂ ਰਿਪਲਾਈ&gt;</b> — VC ਵਿੱਚ ਆਡੀਓ, ਲਿੰਕ ਜਾਂ ਪਲੇਲਿਸਟ ਚਲਾਓ\n"
            "• <b>/vplay &lt;ਨਾਂ, ਲਿੰਕ ਜਾਂ ਵੀਡੀਓ&gt;</b> — VC ਵਿੱਚ ਵੀਡੀਓ ਚਲਾਓ\n"
            "• <b>/playforce / /vplayforce</b> — ਤੁਰੰਤ ਚਲਾਓ (ਐਡਮਿਨ)\n"
            "• <b>/playmode</b> — ਗਰੁੱਪ ਪਲੇਅ ਮੋਡ ਬਦਲੋ\n"
            "• <b>/queue</b> — ਆਉਣ ਵਾਲੇ ਗੀਤਾਂ ਦੀ ਸੂਚੀ\n"
            "• <b>/recents</b> ਅਤੇ <b>/grouprecents</b> — ਤੁਹਾਡੇ ਤੇ ਗਰੁੱਪ ਦੇ ਹਾਲੀਆ ਗੀਤ\n"
            "• <b>/playlist [create | add | delete]</b> — ਕਲਾਊਡ ਪਲੇਲਿਸਟ ਬਣਾਓ ਤੇ ਸ਼ੇਅਰ ਕਰੋ\n"
            "• <b>/voteskip</b> — ਗੀਤ ਸਕਿਪ ਕਰਨ ਲਈ ਵੋਟ ਕਰੋ\n"
            "• <b>/topsongs</b> ਅਤੇ <b>/toplisteners</b> — ਸਿਖਰਲੇ ਗੀਤ ਤੇ ਸਰੋਤੇ\n"
            "• <b>/wrapped / /wrappedcard</b> — HD ਮਿਊਜ਼ਿਕ ਰੈਪਡ ਕਾਰਡ\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — 1-ਟੈਪ ਮੂਡ ਰੇਡੀਓ"
        ),
        "hb7": (
            "<b><u>❖ ਮਾਲਕ ਤੇ ਸੂਡੋ ਕਮਾਂਡਾਂ :</u></b>\n\n"
            "• <b>/clean</b> — ਡਿਸਕ ਵਰਤੋਂ ਦੇਖੋ ਤੇ ਕੈਸ਼ ਸਾਫ਼ ਕਰੋ\n"
            "• <b>/logs</b> — ਬੋਟ ਲੌਗਸ ਲਓ\n"
            "• <b>/logger [enable | disable]</b> — ਲੌਗਿੰਗ ਚਾਲੂ/ਬੰਦ\n"
            "• <b>/maintenance [enable | disable]</b> — ਮੇਨਟੇਨੈਂਸ ਮੋਡ\n"
            "• <b>/speedtest</b> — ਸਰਵਰ ਸਪੀਡ ਟੈਸਟ\n"
            "• <b>/restart</b> — ਬੋਟ ਰੀਸਟਾਰਟ ਕਰੋ\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — ਗਲੋਬਲ ਬੈਨ ਪ੍ਰਬੰਧਨ\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — ਸੂਡੋ ਪ੍ਰਬੰਧਨ\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — ਸਟਾਰਟ ਬਟਨ ਲਿੰਕ\n"
            "• <b>/setstart [ਇਮੋਜੀ | ਸਟਿੱਕਰ ਰਿਪਲਾਈ | off | default]</b> — 3-ਸਕਿੰਟ <code>/start</code> ਇੰਟਰੋ"
        ),
        "hb8": (
            "<b><u>❖ ਸਰਗਰਮ ਵੌਇਸ / ਵੀਡੀਓ ਚੈਟ [ਸੂਡੋ] :</u></b>\n\n"
            "• <b>/ac</b> — ਸਰਗਰਮ ਚੈਟਾਂ ਦੀ ਗਿਣਤੀ\n"
            "• <b>/activevoice</b> — ਸਰਗਰਮ ਵੌਇਸ ਚੈਟਾਂ ਦੀ ਸੂਚੀ\n"
            "• <b>/activevideo</b> — ਸਰਗਰਮ ਵੀਡੀਓ ਚੈਟਾਂ ਦੀ ਸੂਚੀ\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — ਖਾਲੀ VC ਆਟੋ-ਐਂਡ\n"
            "• <b>/autoleave [enable | disable]</b> — ਅਸਿਸਟੈਂਟ ਆਟੋ-ਲੀਵ"
        ),
        "hb9": (
            "<b><u>❖ ਸ਼ੁਰੂਆਤ ਤੇ ਸੈਟਿੰਗਾਂ :</u></b>\n\n"
            "• <b>/start</b> — ਬੋਟ ਮੇਨੂ ਤੇ ਮਿਨੀ ਐਪ ਖੋਲ੍ਹੋ\n"
            "• <b>/help</b> — ਕਮਾਂਡਾਂ ਤੇ ਪੂਰੀ ਗਾਈਡ (TXT + PDF)\n"
            "• <b>/settings</b> — ਗਰੁੱਪ ਸੈਟਿੰਗਾਂ ਤੇ ਕੰਟਰੋਲ ਪੈਨਲ\n"
            "• <b>/lang</b> — ਭਾਸ਼ਾ ਬਦਲੋ (14 ਪੂਰੀਆਂ ਭਾਸ਼ਾਵਾਂ)\n"
            "• <b>/reload</b> — ਐਡਮਿਨ ਕੈਸ਼ ਰਿਫਰੈਸ਼ ਕਰੋ\n"
            "• <b>/reboot</b> — ਚੈਟ ਲਈ ਬੋਟ ਰੀਬੂਟ ਕਰੋ"
        ),
        "hb10": (
            "<b><u>❖ ਲਾਈਵ VC ਆਡੀਓ FX ਤੇ ਸਲੀਪ ਟਾਈਮਰ :</u></b>\n\n"
            "<b>🎛 ਆਡੀਓ ਇਫੈਕਟਸ ਸਟੂਡੀਓ (ਐਡਮਿਨ) :</b>\n"
            "• <b>/fx</b> — ਲਾਈਵ ਇਫੈਕਟਸ ਪੈਨਲ ਖੋਲ੍ਹੋ\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — ਸਪੀਡ (0.5x – 2.0x)\n\n"
            "<b>🌙 ਸਲੀਪ ਟਾਈਮਰ (ਐਡਮਿਨ) :</b>\n"
            "• <b>/sleep</b> — ਤੁਰੰਤ ਟਾਈਮਰ ਬਟਨ\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ ਰੈਪਡ, ਟਾਪ ਚਾਰਟ, ਵੋਟ-ਸਕਿਪ ਤੇ ਕੁਇਜ਼ :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD ਗਰੁੱਪ ਰੈਪਡ ਕਾਰਡ\n"
            "• <b>/wrapped auto on | off</b> — ਹਫ਼ਤਾਵਾਰੀ ਆਟੋ-ਰੈਪਡ\n"
            "• <b>/topsongs [all]</b> ਅਤੇ <b>/toplisteners [all]</b> — ਟਾਪ ਚਾਰਟ\n"
            "• <b>/voteskip [on | off]</b> — ਕਮਿਊਨਿਟੀ ਵੋਟ-ਸਕਿਪ\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — ਗਰੁੱਪ ਕਾਰਡ ਤੇ ਸੰਗੀਤ\n"
            "• <b>/quiz [on | off | now]</b> ਅਤੇ <b>/qlcard [all]</b> — ਰੋਜ਼ਾਨਾ ਮਿਊਜ਼ਿਕ ਕੁਇਜ਼"
        ),
        "hb12": (
            "<b><u>❖ ਮਿਨੀ ਐਪ ਤੇ ਭਾਸ਼ਾ :</u></b>\n\n"
            "<b>🎧 ਮਿਊਜ਼ਿਕ ਮਿਨੀ ਐਪ :</b>\n"
            "• <b>/start</b> — ਮਿਨੀ ਐਪ ਤੇ ਮੇਨੂ ਖੋਲ੍ਹੋ\n"
            "• ਟ੍ਰੈਂਡਿੰਗ ਗੀਤ, ਕਲਾਊਡ ਪਲੇਲਿਸਟ, ਹਾਲੀਆ ਗੀਤ ਤੇ ਸ਼ੇਅਰ ਲਿੰਕ\n"
            "• ਪ੍ਰਾਈਵੇਟ DM ਲਿਰਿਕਸ, VC ਸਰੋਤੇ, ਆਡੀਓ FX ਤੇ ਸਲੀਪ ਟਾਈਮਰ\n\n"
            "<b>🌐 ਭਾਸ਼ਾ :</b>\n"
            "• <b>/lang</b> — 14 ਪੂਰੀਆਂ ਭਾਸ਼ਾਵਾਂ ਵਿੱਚੋਂ ਚੁਣੋ"
        ),
    },
    "pt": {
        "hb1": (
            "<b><u>❖ Comandos de Admin :</u></b>\n\n"
            "• <b>/pause</b> — Pausar a transmissão atual\n"
            "• <b>/resume</b> — Retomar a reprodução pausada\n"
            "• <b>/replay</b> — Reiniciar a faixa atual do 00:00\n"
            "• <b>/skip</b> — Pular para a próxima música\n"
            "• <b>/stop ou /end</b> — Parar e limpar a fila\n"
            "• <b>/queuelimit [1-25 | off]</b> — Limite máximo na fila por usuário\n"
            "• <b>/dplay [on | off]</b> — Permitir ou bloquear faixas duplicadas\n"
            "• <b>/seek &lt;seg&gt; / /seekback</b> — Avançar ou retroceder\n"
            "• <b>/speed</b> — Alterar velocidade (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — Efeitos de áudio ao vivo\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — Temporizador de sono\n"
            "• <b>/loop [1-10 | off]</b> e <b>/shuffle</b> — Repetir e embaralhar\n"
            "• <b>/voteskip on | off</b> — Ativar/desativar voto para pular\n"
            "• <b>/wrapped auto on | off</b> — Resumo semanal automático\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Cartões de VC e música\n"
            "• <b>/reload</b> — Atualizar cache de administradores"
        ),
        "hb2": (
            "<b><u>❖ Usuários Autorizados (Auth) :</u></b>\n\n"
            "• <b>/auth [usuário / resposta]</b> — Conceder controle musical\n"
            "• <b>/unauth [usuário / resposta]</b> — Remover permissão\n"
            "• <b>/authusers</b> — Listar usuários autorizados"
        ),
        "hb3": (
            "<b><u>❖ Lista Negra e Bloqueios [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [ID do chat]</b> — Bloquear grupo\n"
            "• <b>/whitelistchat [ID do chat]</b> — Remover da lista negra\n"
            "• <b>/blacklistedchat</b> — Ver grupos bloqueados\n"
            "• <b>/block [usuário / resposta]</b> — Bloquear usuário\n"
            "• <b>/unblock [usuário / resposta]</b> — Desbloquear usuário\n"
            "• <b>/blocked</b> — Ver usuários bloqueados"
        ),
        "hb4": (
            "<b><u>❖ Transmissão / Broadcast [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [mensagem ou resposta]</b> — Abrir painel interativo de broadcast\n"
            "• <code>-user</code> — Enviar para todos os usuários no privado\n"
            "• <code>-group</code> — Enviar para todos os grupos\n"
            "• <code>-pin</code> — Fixar mensagem nos grupos\n"
            "• <code>-quoted</code> / <code>-normal</code> — Encaminhado ou cópia limpa"
        ),
        "hb5": (
            "<b><u>❖ Ping e Estatísticas :</u></b>\n\n"
            "• <b>/ping</b> — Ver ping ao vivo e status do servidor\n"
            "• <b>/stats</b> — Ver estatísticas globais do bot"
        ),
        "hb6": (
            "<b><u>❖ Reprodução e Ouvintes :</u></b>\n\n"
            "• <b>/play &lt;nome, link ou resposta&gt;</b> — Tocar áudio, link ou playlist no VC\n"
            "• <b>/vplay &lt;nome, link ou vídeo&gt;</b> — Tocar vídeo no VC\n"
            "• <b>/playforce / /vplayforce</b> — Tocar imediatamente (admins)\n"
            "• <b>/playmode</b> — Alterar modo de reprodução do grupo\n"
            "• <b>/queue</b> — Ver fila de músicas\n"
            "• <b>/recents</b> e <b>/grouprecents</b> — Suas 10 recentes e 15 do grupo\n"
            "• <b>/playlist [create | add | delete]</b> — Criar e compartilhar playlists na nuvem\n"
            "• <b>/voteskip</b> — Votar para pular a música atual\n"
            "• <b>/topsongs</b> e <b>/toplisteners</b> — Top músicas e ouvintes\n"
            "• <b>/wrapped / /wrappedcard</b> — Cartão HD Music Wrapped do grupo\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — Rádio por humor em 1 toque"
        ),
        "hb7": (
            "<b><u>❖ Comandos de Dono e Sudo :</u></b>\n\n"
            "• <b>/clean</b> — Verificar disco e limpar cache\n"
            "• <b>/logs</b> — Baixar logs do bot\n"
            "• <b>/logger [enable | disable]</b> — Registro de atividades\n"
            "• <b>/maintenance [enable | disable]</b> — Modo manutenção\n"
            "• <b>/speedtest</b> — Testar velocidade do servidor\n"
            "• <b>/restart</b> — Reiniciar o bot\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Banimentos globais\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Gerenciar sudos\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — Links dos botões /start\n"
            "• <b>/setstart [emoji | responder figurinha | off | default]</b> — Intro de 3s no <code>/start</code>"
        ),
        "hb8": (
            "<b><u>❖ Chamadas Ativas [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — Contagem de chamadas ativas\n"
            "• <b>/activevoice</b> — Lista de chats de voz ativos\n"
            "• <b>/activevideo</b> — Lista de chats de vídeo ativos\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — Encerrar auto quando VC vazio\n"
            "• <b>/autoleave [enable | disable]</b> — Saída automática do assistente"
        ),
        "hb9": (
            "<b><u>❖ Início e Configurações :</u></b>\n\n"
            "• <b>/start</b> — Abrir menu e Mini App\n"
            "• <b>/help</b> — Comandos e guia completo (TXT + PDF)\n"
            "• <b>/settings</b> — Configurações do grupo e painel rápido\n"
            "• <b>/lang</b> — Mudar idioma (14 idiomas completos)\n"
            "• <b>/reload</b> — Atualizar cache de admins\n"
            "• <b>/reboot</b> — Reinicializar bot neste chat"
        ),
        "hb10": (
            "<b><u>❖ Áudio FX ao Vivo e Sleep Timer :</u></b>\n\n"
            "<b>🎛 Estúdio de Efeitos (Admins) :</b>\n"
            "• <b>/fx</b> — Abrir painel de efeitos ao vivo\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — Velocidade (0.5x – 2.0x)\n\n"
            "<b>🌙 Temporizador de Sono (Admins) :</b>\n"
            "• <b>/sleep</b> — Botões rápidos do temporizador\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped, Rankings, Vote-Skip e Quiz :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — Cartão HD Wrapped do grupo\n"
            "• <b>/wrapped auto on | off</b> — Wrapped semanal automático\n"
            "• <b>/topsongs [all]</b> e <b>/toplisteners [all]</b> — Rankings\n"
            "• <b>/voteskip [on | off]</b> — Voto comunitário para pular\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Cartões de VC e música\n"
            "• <b>/quiz [on | off | now]</b> e <b>/qlcard [all]</b> — Quiz musical diário e placar"
        ),
        "hb12": (
            "<b><u>❖ Mini App e Idioma :</u></b>\n\n"
            "<b>🎧 Mini App de Música :</b>\n"
            "• <b>/start</b> — Abrir Mini App e menu\n"
            "• Descoberta, playlists na nuvem, recentes e compartilhamento\n"
            "• Letras no privado, ouvintes ao vivo, FX e sleep timer\n\n"
            "<b>🌐 Idioma :</b>\n"
            "• <b>/lang</b> — Escolha entre 14 idiomas completos"
        ),
    },
    "ru": {
        "hb1": (
            "<b><u>❖ Команды администратора :</u></b>\n\n"
            "• <b>/pause</b> — Поставить поток на паузу\n"
            "• <b>/resume</b> — Возобновить воспроизведение\n"
            "• <b>/replay</b> — Перезапустить текущий трек с 00:00\n"
            "• <b>/skip</b> — Перейти к следующему треку\n"
            "• <b>/stop или /end</b> — Остановить музыку и очистить очередь\n"
            "• <b>/queuelimit [1-25 | off]</b> — Лимит треков в очереди на участника\n"
            "• <b>/dplay [on | off]</b> — Разрешить или запретить дубликаты\n"
            "• <b>/seek &lt;сек&gt; / /seekback</b> — Перемотка вперед/назад\n"
            "• <b>/speed</b> — Скорость воспроизведения (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — Живые аудиоэффекты\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — Таймер сна\n"
            "• <b>/loop [1-10 | off]</b> и <b>/shuffle</b> — Повтор и перемешивание\n"
            "• <b>/voteskip on | off</b> — Вкл/выкл голосование за пропуск\n"
            "• <b>/wrapped auto on | off</b> — Еженедельный авто-Wrapped\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Карточки VC и музыка\n"
            "• <b>/reload</b> — Обновить кэш администраторов"
        ),
        "hb2": (
            "<b><u>❖ Авторизованные пользователи (Auth) :</u></b>\n\n"
            "• <b>/auth [пользователь / ответ]</b> — Выдать права управления музыкой\n"
            "• <b>/unauth [пользователь / ответ]</b> — Убрать права\n"
            "• <b>/authusers</b> — Список авторизованных пользователей"
        ),
        "hb3": (
            "<b><u>❖ Черный список и блокировки [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [ID чата]</b> — Добавить чат в ЧС\n"
            "• <b>/whitelistchat [ID чата]</b> — Убрать чат из ЧС\n"
            "• <b>/blacklistedchat</b> — Список заблокированных чатов\n"
            "• <b>/block [пользователь / ответ]</b> — Заблокировать пользователя\n"
            "• <b>/unblock [пользователь / ответ]</b> — Разблокировать пользователя\n"
            "• <b>/blocked</b> — Список заблокированных пользователей"
        ),
        "hb4": (
            "<b><u>❖ Рассылка [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [сообщение или ответ]</b> — Открыть панель рассылки\n"
            "• <code>-user</code> — Всем пользователям в ЛС\n"
            "• <code>-group</code> — Во все группы\n"
            "• <code>-pin</code> — Закрепить сообщение в группах\n"
            "• <code>-quoted</code> / <code>-normal</code> — Пересылка или чистая копия"
        ),
        "hb5": (
            "<b><u>❖ Пинг и статистика :</u></b>\n\n"
            "• <b>/ping</b> — Пинг, аптайм и состояние сервера\n"
            "• <b>/stats</b> — Глобальная статистика бота"
        ),
        "hb6": (
            "<b><u>❖ Воспроизведение и слушатели :</u></b>\n\n"
            "• <b>/play &lt;название, ссылка или ответ&gt;</b> — Включить аудио, ссылку или плейлист в VC\n"
            "• <b>/vplay &lt;название, ссылка или видео&gt;</b> — Включить видео в VC\n"
            "• <b>/playforce / /vplayforce</b> — Включить немедленно (админы)\n"
            "• <b>/playmode</b> — Изменить режим воспроизведения\n"
            "• <b>/queue</b> — Показать очередь треков\n"
            "• <b>/recents</b> и <b>/grouprecents</b> — Недавние треки (личные и группы)\n"
            "• <b>/playlist [create | add | delete]</b> — Облачные плейлисты и обмен\n"
            "• <b>/voteskip</b> — Голосовать за пропуск трека\n"
            "• <b>/topsongs</b> и <b>/toplisteners</b> — Топ треков и слушателей\n"
            "• <b>/wrapped / /wrappedcard</b> — HD-карточка итогов группы\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — Радио по настроению"
        ),
        "hb7": (
            "<b><u>❖ Команды владельца и Sudo :</u></b>\n\n"
            "• <b>/clean</b> — Проверить диск и очистить кэш\n"
            "• <b>/logs</b> — Получить логи бота\n"
            "• <b>/logger [enable | disable]</b> — Вкл/выкл логирование\n"
            "• <b>/maintenance [enable | disable]</b> — Режим обслуживания\n"
            "• <b>/speedtest</b> — Тест скорости сервера\n"
            "• <b>/restart</b> — Перезапустить бота\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Глобальные баны\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Управление Sudo\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — Ссылки кнопок /start\n"
            "• <b>/setstart [эмодзи | ответ стикером | off | default]</b> — Настройка 3-сек. интро <code>/start</code>"
        ),
        "hb8": (
            "<b><u>❖ Активные голосовые / видеочаты [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — Количество активных VC\n"
            "• <b>/activevoice</b> — Список активных голосовых чатов\n"
            "• <b>/activevideo</b> — Список активных видеочатов\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — Авто-стоп при пустом VC\n"
            "• <b>/autoleave [enable | disable]</b> — Авто-выход ассистента"
        ),
        "hb9": (
            "<b><u>❖ Старт и настройки :</u></b>\n\n"
            "• <b>/start</b> — Открыть меню и Mini App\n"
            "• <b>/help</b> — Команды и полное руководство (TXT + PDF)\n"
            "• <b>/settings</b> — Настройки группы и быстрая панель\n"
            "• <b>/lang</b> — Выбрать язык (14 полных языков)\n"
            "• <b>/reload</b> — Обновить кэш админов\n"
            "• <b>/reboot</b> — Перезагрузить бота для чата"
        ),
        "hb10": (
            "<b><u>❖ Аудиоэффекты и таймер сна :</u></b>\n\n"
            "<b>🎛 Студия эффектов (Админы) :</b>\n"
            "• <b>/fx</b> — Открыть панель аудиоэффектов\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — Скорость (0.5x – 2.0x)\n\n"
            "<b>🌙 Таймер сна (Админы) :</b>\n"
            "• <b>/sleep</b> — Быстрые кнопки таймера\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped, чарты, Vote-Skip и квиз :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD-карточка Wrapped группы\n"
            "• <b>/wrapped auto on | off</b> — Еженедельный авто-Wrapped\n"
            "• <b>/topsongs [all]</b> и <b>/toplisteners [all]</b> — Рейтинги\n"
            "• <b>/voteskip [on | off]</b> — Голосование за пропуск\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — Карточки VC и музыка\n"
            "• <b>/quiz [on | off | now]</b> и <b>/qlcard [all]</b> — Ежедневный муз-квиз и рейтинг"
        ),
        "hb12": (
            "<b><u>❖ Mini App и язык :</u></b>\n\n"
            "<b>🎧 Музыкальный Mini App :</b>\n"
            "• <b>/start</b> — Запустить Mini App и меню\n"
            "• Подборки, облачные плейлисты, история и обмен в 1 клик\n"
            "• Тексты песен в ЛС, счетчик слушателей VC, FX и таймер сна\n\n"
            "<b>🌐 Язык :</b>\n"
            "• <b>/lang</b> — Переключение между 14 полными языками"
        ),
    },
    "tr": {
        "hb1": (
            "<b><u>❖ Yönetici Komutları :</u></b>\n\n"
            "• <b>/pause</b> — Çalan yayını duraklat\n"
            "• <b>/resume</b> — Duraklatılan yayını devam ettir\n"
            "• <b>/replay</b> — Mevcut şarkıyı 00:00'dan yeniden başlat\n"
            "• <b>/skip</b> — Sonraki şarkıya geç\n"
            "• <b>/stop veya /end</b> — Müziği durdur ve sırayı temizle\n"
            "• <b>/queuelimit [1-25 | off]</b> — Kullanıcı başına sıra limiti\n"
            "• <b>/dplay [on | off]</b> — Tekrarlanan şarkıları aç veya kapat\n"
            "• <b>/seek &lt;sn&gt; / /seekback</b> — İleri/geri sar\n"
            "• <b>/speed</b> — Çalma hızı (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — Canlı ses efektleri\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — Uyku zamanlayıcısı\n"
            "• <b>/loop [1-10 | off]</b> ve <b>/shuffle</b> — Döngü ve karıştırma\n"
            "• <b>/voteskip on | off</b> — Oy ile geçmeyi aç veya kapat\n"
            "• <b>/wrapped auto on | off</b> — Haftalık otomatik Wrapped\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — VC kartları ve müzik\n"
            "• <b>/reload</b> — Yönetici önbelleğini yenile"
        ),
        "hb2": (
            "<b><u>❖ Yetkili Kullanıcılar (Auth) :</u></b>\n\n"
            "• <b>/auth [kullanıcı / yanıt]</b> — Müzik yönetim yetkisi ver\n"
            "• <b>/unauth [kullanıcı / yanıt]</b> — Yetkiyi kaldır\n"
            "• <b>/authusers</b> — Yetkili kullanıcıları listele"
        ),
        "hb3": (
            "<b><u>❖ Kara Liste ve Engelleme [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [sohbet ID]</b> — Grubu kara listeye al\n"
            "• <b>/whitelistchat [sohbet ID]</b> — Kara listeden çıkar\n"
            "• <b>/blacklistedchat</b> — Kara listedeki sohbetler\n"
            "• <b>/block [kullanıcı / yanıt]</b> — Kullanıcıyı engelle\n"
            "• <b>/unblock [kullanıcı / yanıt]</b> — Engeli kaldır\n"
            "• <b>/blocked</b> — Engellenen kullanıcılar"
        ),
        "hb4": (
            "<b><u>❖ Duyuru / Broadcast [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [mesaj veya yanıt]</b> — Etkileşimli duyuru paneli\n"
            "• <code>-user</code> — Tüm DM kullanıcılarına gönder\n"
            "• <code>-group</code> — Tüm gruplara gönder\n"
            "• <code>-pin</code> — Gruplarda sabitle\n"
            "• <code>-quoted</code> / <code>-normal</code> — Alıntılı iletim veya temiz kopya"
        ),
        "hb5": (
            "<b><u>❖ Ping ve İstatistikler :</u></b>\n\n"
            "• <b>/ping</b> — Canlı ping ve sistem durumu\n"
            "• <b>/stats</b> — Botun genel istatistikleri"
        ),
        "hb6": (
            "<b><u>❖ Oynatma ve Dinleyici Komutları :</u></b>\n\n"
            "• <b>/play &lt;ad, bağlantı veya yanıt&gt;</b> — Sesli sohbette müzik veya çalma listesi çal\n"
            "• <b>/vplay &lt;ad, bağlantı veya video&gt;</b> — Görüntülü sohbette video çal\n"
            "• <b>/playforce / /vplayforce</b> — Anında çal (yöneticiler)\n"
            "• <b>/playmode</b> — Grup oynatma modunu değiştir\n"
            "• <b>/queue</b> — Sıradaki şarkıları göster\n"
            "• <b>/recents</b> ve <b>/grouprecents</b> — Son çalınan şarkılar\n"
            "• <b>/playlist [create | add | delete]</b> — Bulut çalma listesi oluştur ve paylaş\n"
            "• <b>/voteskip</b> — Şarkıyı geçmek için oy ver\n"
            "• <b>/topsongs</b> ve <b>/toplisteners</b> — En çok dinlenenler\n"
            "• <b>/wrapped / /wrappedcard</b> — HD Grup Müzik Wrapped kartı\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — Tek dokunuş mod radyosu"
        ),
        "hb7": (
            "<b><u>❖ Sahip ve Sudo Komutları :</u></b>\n\n"
            "• <b>/clean</b> — Disk kullanımı ve önbellek temizliği\n"
            "• <b>/logs</b> — Bot günlüklerini al\n"
            "• <b>/logger [enable | disable]</b> — Aktivite kaydını aç veya kapat\n"
            "• <b>/maintenance [enable | disable]</b> — Bakım modu\n"
            "• <b>/speedtest</b> — Sunucu hız testi\n"
            "• <b>/restart</b> — Botu yeniden başlat\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — Global yasaklama\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Sudo yönetimi\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — Başlangıç buton bağlantıları\n"
            "• <b>/setstart [emoji | çıkartma yanıtı | off | default]</b> — 3 sn <code>/start</code> açılış efekti"
        ),
        "hb8": (
            "<b><u>❖ Aktif Sesli / Görüntülü Sohbetler [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — Aktif sohbet sayısı\n"
            "• <b>/activevoice</b> — Aktif sesli sohbet listesi\n"
            "• <b>/activevideo</b> — Aktif görüntülü sohbet listesi\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — Boş VC otomatik bitirme\n"
            "• <b>/autoleave [enable | disable]</b> — Asistan otomatik ayrılma"
        ),
        "hb9": (
            "<b><u>❖ Başlangıç ve Ayarlar :</u></b>\n\n"
            "• <b>/start</b> — Bot menüsü ve Mini Uygulama\n"
            "• <b>/help</b> — Komutlar ve tam rehber (TXT + PDF)\n"
            "• <b>/settings</b> — Grup ayarları ve hızlı kontrol paneli\n"
            "• <b>/lang</b> — Dil değiştir (14 tam dil)\n"
            "• <b>/reload</b> — Yönetici önbelleğini yenile\n"
            "• <b>/reboot</b> — Sohbet için botu yenile"
        ),
        "hb10": (
            "<b><u>❖ Canlı VC Ses FX ve Uyku Zamanlayıcısı :</u></b>\n\n"
            "<b>🎛 Ses Efekt Stüdyosu (Yöneticiler) :</b>\n"
            "• <b>/fx</b> — Efekt panelini aç\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — Hız (0.5x – 2.0x)\n\n"
            "<b>🌙 Uyku Zamanlayıcısı (Yöneticiler) :</b>\n"
            "• <b>/sleep</b> — Hızlı zamanlayıcı butonları\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ Wrapped, Listeler, Vote-Skip ve Quiz :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — HD Grup Wrapped kartı\n"
            "• <b>/wrapped auto on | off</b> — Haftalık otomatik Wrapped\n"
            "• <b>/topsongs [all]</b> ve <b>/toplisteners [all]</b> — Sıralamalar\n"
            "• <b>/voteskip [on | off]</b> — Topluluk oy-geç\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — VC kartları ve müzik\n"
            "• <b>/quiz [on | off | now]</b> ve <b>/qlcard [all]</b> — Günlük müzik testi ve skor tablosu"
        ),
        "hb12": (
            "<b><u>❖ Mini Uygulama ve Dil :</u></b>\n\n"
            "<b>🎧 Müzik Mini Uygulaması :</b>\n"
            "• <b>/start</b> — Mini Uygulamayı ve menüyü aç\n"
            "• Keşfet, bulut listeleri, geçmiş ve tek dokunuş paylaşım\n"
            "• Özel DM şarkı sözleri, canlı dinleyici sayısı, FX ve uyku zamanlayıcı\n\n"
            "<b>🌐 Dil :</b>\n"
            "• <b>/lang</b> — 14 tam dilden birini seçin"
        ),
    },
    "zh": {
        "hb1": (
            "<b><u>❖ 管理员命令 :</u></b>\n\n"
            "• <b>/pause</b> — 暂停当前播放\n"
            "• <b>/resume</b> — 恢复已暂停的播放\n"
            "• <b>/replay</b> — 从 00:00 重新播放当前曲目\n"
            "• <b>/skip</b> — 跳到下一首歌曲\n"
            "• <b>/stop 或 /end</b> — 停止播放并清空队列\n"
            "• <b>/queuelimit [1-25 | off]</b> — 设置每位成员最大点歌队列数\n"
            "• <b>/dplay [on | off]</b> — 允许或禁止重复点歌\n"
            "• <b>/seek &lt;秒&gt; / /seekback</b> — 快进或快退\n"
            "• <b>/speed</b> — 调整播放速度 (0.5x – 2.0x)\n"
            "• <b>/fx, /slowed, /bass, /nightcore, /8d, /normal</b> — 实时语音音效\n"
            "• <b>/sleep 30m | 1h | 5songs | off</b> — 睡眠定时器\n"
            "• <b>/loop [1-10 | off]</b> 与 <b>/shuffle</b> — 循环与随机播放\n"
            "• <b>/voteskip on | off</b> — 开启/关闭投票切歌\n"
            "• <b>/wrapped auto on | off</b> — 每周自动音乐报告\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — 语音卡片与音乐开关\n"
            "• <b>/reload</b> — 刷新群管理员缓存"
        ),
        "hb2": (
            "<b><u>❖ 授权用户 (Auth) :</u></b>\n\n"
            "• <b>/auth [用户 / 回复]</b> — 授予音乐控制权限\n"
            "• <b>/unauth [用户 / 回复]</b> — 撤销权限\n"
            "• <b>/authusers</b> — 查看群内授权用户列表"
        ),
        "hb3": (
            "<b><u>❖ 黑名单与封禁 [Sudo] :</u></b>\n\n"
            "• <b>/blacklistchat [群ID]</b> — 将群聊加入黑名单\n"
            "• <b>/whitelistchat [群ID]</b> — 移出黑名单\n"
            "• <b>/blacklistedchat</b> — 查看黑名单群聊\n"
            "• <b>/block [用户 / 回复]</b> — 屏蔽用户\n"
            "• <b>/unblock [用户 / 回复]</b> — 取消屏蔽\n"
            "• <b>/blocked</b> — 查看已屏蔽用户"
        ),
        "hb4": (
            "<b><u>❖ 广播消息 [Sudo] :</u></b>\n\n"
            "• <b>/broadcast [消息或回复]</b> — 打开交互式广播面板\n"
            "• <code>-user</code> — 发送给所有私聊用户\n"
            "• <code>-group</code> — 发送给所有群组\n"
            "• <code>-pin</code> — 在群组中置顶消息\n"
            "• <code>-quoted</code> / <code>-normal</code> — 转发引用或纯副本"
        ),
        "hb5": (
            "<b><u>❖ 延迟与统计 :</u></b>\n\n"
            "• <b>/ping</b> — 查看实时延迟与系统状态\n"
            "• <b>/stats</b> — 查看机器人全局统计"
        ),
        "hb6": (
            "<b><u>❖ 播放与听众命令 :</u></b>\n\n"
            "• <b>/play &lt;歌名、链接或回复&gt;</b> — 在语音频道播放音频、链接或歌单\n"
            "• <b>/vplay &lt;歌名、链接或视频回复&gt;</b> — 在视频聊天播放视频\n"
            "• <b>/playforce / /vplayforce</b> — 立即插播 (管理员)\n"
            "• <b>/playmode</b> — 切换群组播放模式\n"
            "• <b>/queue</b> — 查看待播队列\n"
            "• <b>/recents</b> 与 <b>/grouprecents</b> — 个人与群组最近播放\n"
            "• <b>/playlist [create | add | delete]</b> — 创建与分享云端歌单\n"
            "• <b>/voteskip</b> — 投票跳过当前歌曲\n"
            "• <b>/topsongs</b> 与 <b>/toplisteners</b> — 热门歌曲与听众榜\n"
            "• <b>/wrapped / /wrappedcard</b> — 生成高清群音乐报告卡片\n"
            "• <b>/radio [lofi | romantic | party | punjabi | sad | chill | workout]</b> — 一键心情电台"
        ),
        "hb7": (
            "<b><u>❖ 拥有者与 Sudo 命令 :</u></b>\n\n"
            "• <b>/clean</b> — 查看磁盘占用并清理缓存\n"
            "• <b>/logs</b> — 获取运行日志\n"
            "• <b>/logger [enable | disable]</b> — 开关活动日志\n"
            "• <b>/maintenance [enable | disable]</b> — 维护模式\n"
            "• <b>/speedtest</b> — 服务器网速测试\n"
            "• <b>/restart</b> — 重启机器人\n"
            "• <b>/gban / /ungban / /gbannedusers</b> — 全局封禁管理\n"
            "• <b>/addsudo / /delsudo / /sudolist</b> — Sudo 权限管理\n"
            "• <b>/links / /setupdates / /setsupport / /setcustom</b> — 管理启动按钮链接\n"
            "• <b>/setstart [表情 | 回复贴纸 | off | default]</b> — 自定义 3 秒 <code>/start</code> 开场动效"
        ),
        "hb8": (
            "<b><u>❖ 活跃语音 / 视频聊天 [Sudo] :</u></b>\n\n"
            "• <b>/ac</b> — 活跃语音与视频聊天数量\n"
            "• <b>/activevoice</b> — 活跃语音聊天列表\n"
            "• <b>/activevideo</b> — 活跃视频聊天列表\n"
            "• <b>/autoend [enable | disable | 30s | 2m | 5m]</b> — 无人时自动结束\n"
            "• <b>/autoleave [enable | disable]</b> — 助手空闲自动退出"
        ),
        "hb9": (
            "<b><u>❖ 开始与设置 :</u></b>\n\n"
            "• <b>/start</b> — 打开主菜单与小程序\n"
            "• <b>/help</b> — 命令菜单与完整指南 (TXT + PDF)\n"
            "• <b>/settings</b> — 群组设置与一键功能面板\n"
            "• <b>/lang</b> — 切换语言 (完整支持 14 种语言)\n"
            "• <b>/reload</b> — 刷新管理员缓存\n"
            "• <b>/reboot</b> — 重置当前群组机器人状态"
        ),
        "hb10": (
            "<b><u>❖ 实时语音音效与睡眠定时 :</u></b>\n\n"
            "<b>🎛 音效工作室 (管理员) :</b>\n"
            "• <b>/fx</b> — 打开实时音效面板\n"
            "• <b>/slowed</b> · <b>/bass</b> · <b>/nightcore</b> · <b>/8d</b> · <b>/normal</b>\n"
            "• <b>/speed</b> — 播放速度 (0.5x – 2.0x)\n\n"
            "<b>🌙 睡眠定时器 (管理员) :</b>\n"
            "• <b>/sleep</b> — 快捷定时按钮\n"
            "• <b>/sleep 15m | 30m | 1h | 5songs | off</b>"
        ),
        "hb11": (
            "<b><u>❖ 年度报告、榜单、投票切歌与猜歌 :</u></b>\n\n"
            "• <b>/wrapped</b> / <b>/wrappedcard [all]</b> — 高清群音乐报告卡片\n"
            "• <b>/wrapped auto on | off</b> — 每周自动发送报告\n"
            "• <b>/topsongs [all]</b> 与 <b>/toplisteners [all]</b> — 群排行榜\n"
            "• <b>/voteskip [on | off]</b> — 群成员投票切歌\n"
            "• <b>/invite / /joiningcard / /vccard / /mplay [on | off]</b> — 语音卡片与音乐开关\n"
            "• <b>/quiz [on | off | now]</b> 与 <b>/qlcard [all]</b> — 每日音乐猜歌与积分榜"
        ),
        "hb12": (
            "<b><u>❖ 音乐小程序与语言 :</u></b>\n\n"
            "<b>🎧 音乐小程序 :</b>\n"
            "• <b>/start</b> — 打开音乐小程序与主菜单\n"
            "• 发现热门音乐、云端歌单、播放记录与一键分享\n"
            "• 私聊同步歌词、实时听众人数、音效与睡眠定时\n\n"
            "<b>🌐 语言 :</b>\n"
            "• <b>/lang</b> — 在 14 种完整语言间自由切换"
        ),
    },
}
