"""Arabic interface: translate every fixed piece of UI text when Settings → Language = العربية.

install() wraps Tk's text-setting calls (labels, buttons, check boxes, canvas text, StringVar.set,
message boxes), so all windows translate without touching each one. Window titles are left in
English on purpose: Saber recognises her own windows by them. Command templates ("5 play …") are
never translated, so commands keep working.
"""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import tkinter as tk

AR = {
    # main window / HUD
    'COMMENT': 'تعليق', 'NEW CHAT': 'محادثة جديدة', 'ACTIVITY': 'النشاط', 'CHESS': 'شطرنج', 'MIC': 'المايك',
    'MUTE': 'كتم', 'MUTED': 'مكتوم', 'SOUND': 'الصوت', 'STOP': 'إيقاف', 'WAKE': 'التنبيه', 'WAKE ON': 'التنبيه يعمل',
    'WAKE OFF': 'التنبيه متوقف', 'COMMENTS': 'التعليقات', 'TALK ON': 'الكلام يعمل', 'TALK OFF': 'الكلام متوقف',
    'SETTINGS': 'الإعدادات', 'PICTURE': 'صورة', 'IMAGINE': 'تخيّل', 'FREE RAM': 'تحرير الذاكرة', 'SCAN': 'مسح',
    'SCAN ON': 'المسح يعمل', 'RESTART': 'إعادة تشغيل', 'RESTARTING': 'إعادة التشغيل', 'Saber will be back in a few seconds.': 'سيبر ستعود خلال ثوانٍ.',
    'MINI': 'مصغّر', 'HIDE': 'إخفاء', 'CLOSE': 'إغلاق', 'SEND': 'إرسال', 'ONLINE': 'متصلة',
    ' ⚔ ONLINE ': ' ⚔ متصلة ', 'QUICK //': 'سريع //', 'ROYAL\nCOMPANION': 'الرفيقة\nالملكية',
    'At your service.': 'في خدمتك.', 'Awaiting your command': 'بانتظار أمرك', 'Stopped.': 'توقفت.', 'Stopping…': 'جارٍ الإيقاف…',
    'Replying…': 'أرد…', 'Summoning Saber…': 'استدعاء سيبر…', 'Switching models…': 'تبديل النماذج…',
    'Looking at your screen…': 'أنظر إلى شاشتك…', 'Preparing microphone…': 'تجهيز المايك…',
    'Listening · speak one phrase (up to 12 seconds)': 'أستمع · قل جملة واحدة (حتى 12 ثانية)',
    'Review your words, then send.': 'راجع كلامك ثم أرسل.', 'Audio muted': 'الصوت مكتوم',
    'Audio muted. Click the mic to record one phrase.': 'الصوت مكتوم. اضغط المايك لتسجيل جملة.',
    'Message copied.': 'تم نسخ الرسالة.', 'Conversation cleared. Saved preferences are unchanged.': 'تم مسح المحادثة. الإعدادات المحفوظة لم تتغير.',
    'Busy right now. Try again in a moment.': 'مشغولة الآن. حاول بعد لحظة.',
    'Finish or stop the current task first.': 'أنهِ المهمة الحالية أو أوقفها أولاً.',
    'Finish the current task or recording first.': 'أنهِ المهمة أو التسجيل الحالي أولاً.',
    'Finish or stop the current task before changing the model.': 'أنهِ المهمة الحالية أو أوقفها قبل تغيير النموذج.',
    'Finish or stop the current task before freeing memory.': 'أنهِ المهمة الحالية أو أوقفها قبل تحرير الذاكرة.',
    'Stop the current task before starting a new chat.': 'أوقف المهمة الحالية قبل بدء محادثة جديدة.',
    'Enable screen reading in Settings first.': 'فعّل قراءة الشاشة من الإعدادات أولاً.',
    'A comment is already being prepared.': 'هناك تعليق قيد التحضير.', 'Nothing worth commenting on right now.': 'لا شيء يستحق التعليق الآن.',
    'Cancelled her message.': 'تم إلغاء رسالتها.', 'Memory released · next reply reloads the model.': 'تم تحرير الذاكرة · الرد القادم يعيد تحميل النموذج.',
    'Releasing model memory…': 'تحرير ذاكرة النموذج…', 'Model needs attention': 'النموذج يحتاج انتباهك',
    'Microphone needs attention': 'المايك يحتاج انتباهك', 'Saved. Controls apply to the next task.': 'تم الحفظ. تُطبّق على المهمة القادمة.',
    'Loading the new models — Saber will be ready in a moment.': 'تحميل النماذج الجديدة — سيبر ستكون جاهزة بعد لحظة.',
    'The model is already running or loading.': 'النموذج يعمل أو يُحمَّل بالفعل.', 'This voice clip could not be played.': 'تعذّر تشغيل هذا المقطع الصوتي.',
    'Please split this into shorter messages (8000 characters maximum).': 'قسّمها إلى رسائل أقصر (8000 حرف كحد أقصى).',
    'No fresh screen frame. Enable live screen reading and select an app.': 'لا توجد لقطة حديثة للشاشة. فعّل القراءة المباشرة واختر تطبيقاً.',
    'Drop one PNG or JPEG picture at a time.': 'أفلت صورة PNG أو JPEG واحدة في كل مرة.',
    'Interface preview · model is not running': 'معاينة الواجهة · النموذج لا يعمل',
    'Full desktop snapshot. Close and reopen to refresh.': 'لقطة كاملة لسطح المكتب. أغلق وافتح للتحديث.',
    'TASK COMPLETE': 'اكتملت المهمة', 'TASK FAILED': 'فشلت المهمة', 'SABER IS THINKING': 'سيبر تفكر',
    'SCAN ZONE ONLINE': 'منطقة المسح تعمل', 'Drag the frame over what I should work on. Commands start there.': 'اسحب الإطار فوق ما أعمل عليه. الأوامر تبدأ من هناك.',
    'SELF-DIRECTED': 'تصرّف ذاتي', 'Saber chose an activity…': 'سيبر اختارت نشاطاً…', 'SABER WANTS TO TEXT': 'سيبر تريد أن تراسل',
    'She is about to post a short message in your open Discord chat.': 'ستنشر رسالة قصيرة في محادثة ديسكورد المفتوحة.',
    'NOW ›': 'الآن ›', '✕ CANCEL': '✕ إلغاء', 'ENTER ↵': 'إدخال ↵',
    'Link to Avalon secured. Ready when you are.': 'الاتصال بأفالون آمن. جاهزة متى ما كنت جاهزاً.',
    '> TYPE A MESSAGE_': '> اكتب رسالة_', '[ CTRL+ALT+ESC ] KILL TASK': '[ CTRL+ALT+ESC ] إنهاء المهمة',
    # quick chips + command deck (labels only; the commands themselves stay English)
    '♪ PLAY SONG': '♪ تشغيل أغنية', '✉ DISCORD SEND': '✉ إرسال ديسكورد', '↩ DISCORD REPLY': '↩ رد ديسكورد',
    '▣ OPEN APP': '▣ فتح تطبيق', '✕ CLOSE APP': '✕ إغلاق تطبيق', '♞ CHESS': '♞ شطرنج',
    '◢ VOL': '◢ الصوت', '∅ MUTE': '∅ كتم', '⏯ PAUSE': '⏯ إيقاف مؤقت', '⏭ NEXT': '⏭ التالي',
    '☎ CALL': '☎ اتصال', '● MIC': '● المايك', '◐ DEAFEN': '◐ كتم السماعة', '■ END STREAM': '■ إنهاء البث',
    '⏏ KICK': '⏏ طرد', '✖ LEAVE': '✖ مغادرة',
    # settings shell
    'Presence & controls': 'الحضور والتحكم', 'Memory': 'الذاكرة', 'Apps': 'التطبيقات', 'Microphone': 'المايك',
    'Model & vision': 'النموذج والرؤية', 'Image generation': 'توليد الصور', 'Self-directed': 'التصرّف الذاتي', 'Voice': 'الصوت',
    'how saber looks, sounds and behaves on your desktop': 'شكل سيبر وصوتها وتصرفها على سطح المكتب',
    'things saber should always remember about you': 'أشياء يجب أن تتذكرها سيبر عنك دائماً', 'apps saber can open by name': 'تطبيقات تفتحها سيبر بالاسم',
    'voice input, language and wake word': 'الإدخال الصوتي واللغة وكلمة التنبيه',
    'runtime, chat model, commands model, screen reading': 'المحرّك ونموذج المحادثة ونموذج الأوامر وقراءة الشاشة',
    'local image engine and model profiles': 'محرّك الصور المحلي وملفات النماذج', 'routines saber may start on her own': 'أنشطة قد تبدأها سيبر بنفسها',
    'saber speaking out loud and voice cloning': 'كلام سيبر بصوت عالٍ واستنساخ الصوت',
    '▶  SAVE CONFIG': '▶  حفظ الإعدادات', 'ABORT': 'إلغاء',
    # presence page
    'Always on top': 'دائماً في المقدمة', 'Play selected voice clip when clicked': 'تشغيل المقطع الصوتي المختار عند النقر',
    'Play a random voice line with each reply': 'تشغيل جملة صوتية عشوائية مع كل رد', 'Enable computer actions': 'تفعيل التحكم بالكمبيوتر',
    'Ask before actions (off = automatic)': 'اسأل قبل التنفيذ (إيقاف = تلقائي)', 'Allow screen reading': 'السماح بقراءة الشاشة',
    'Live screen context (refresh every 2 seconds)': 'سياق الشاشة المباشر (تحديث كل ثانيتين)', 'Animated magical background': 'خلفية سحرية متحركة',
    'Listen for Saber and execute spoken requests': 'الاستماع لكلمة "سيبر" وتنفيذ الطلبات المنطوقة',
    'Occasional spontaneous screen comments': 'تعليقات عفوية على الشاشة من وقت لآخر',
    'Character tone: clean or bold (swearing / non-graphic adult humor)': 'نبرة الشخصية: نظيفة أو جريئة (شتائم / مزاح للبالغين)',
    'Automatic mode executes supported actions without approval.\nCtrl + Alt + Esc stops work and switches wake listening off.':
        'الوضع التلقائي ينفّذ الأوامر المدعومة دون موافقة.\nCtrl + Alt + Esc يوقف العمل ويطفئ الاستماع للتنبيه.',
    'Comments start 20 seconds after each reply. If you do not answer,\nshe waits longer each time (up to 10 minutes) instead of spamming.\nThey briefly wait while you type, record, or run a task.\nStart with 5 for commands. Everything else is chat.':
        'تبدأ التعليقات بعد 20 ثانية من كل رد. إن لم ترد،\nتنتظر أطول في كل مرة (حتى 10 دقائق) بدل الإزعاج.\nتتوقف مؤقتاً أثناء الكتابة أو التسجيل أو تنفيذ مهمة.\nابدأ بـ 5 للأوامر. كل شيء آخر محادثة.',
    'Facts and preferences Saber should remember:': 'حقائق وتفضيلات يجب أن تتذكرها سيبر:',
    'App alias': 'اسم التطبيق', 'App alias (example: opera)': 'اسم التطبيق (مثال: opera)', 'Path to its .exe': 'مسار ملف exe',
    'Browse': 'استعراض', 'Choose an existing .exe and a short alias.': 'اختر ملف exe موجوداً واسماً قصيراً.',
    # microphone page
    'Say “Saber, open Notepad” or say “Saber”, pause, then speak.\nWake commands are sent automatically. Manual microphone input is reviewed.\nListening pauses during replies and voice clips.':
        'قل “سيبر، افتحي المفكرة” أو قل “سيبر” ثم توقف وتكلم.\nأوامر التنبيه تُرسل تلقائياً. الإدخال اليدوي من المايك يُراجع أولاً.\nيتوقف الاستماع أثناء الردود والمقاطع الصوتية.',
    'Recognition language (en, ar, or auto)': 'لغة التعرّف (en أو ar أو auto)', 'Audio source': 'مصدر الصوت',
    'Mute all audio input': 'كتم كل الإدخال الصوتي', 'Microphone input': 'إدخال المايك',
    'Desktop requires a Stereo Mix / loopback input listed below.\nBoth mixes your microphone (device below) with desktop audio.\nMicrophone mode never falls back to a desktop mixer.\nA physical mic can still hear speakers; headphones prevent that.':
        'وضع سطح المكتب يحتاج مدخل Stereo Mix أو loopback من القائمة.\nوضع "الاثنين" يمزج المايك (الجهاز أدناه) مع صوت الجهاز.\nوضع المايك لا يتحول أبداً لصوت سطح المكتب.\nالمايك الحقيقي قد يلتقط السماعات؛ سماعات الرأس تمنع ذلك.',
    'Local Whisper small · CPU · voice activity filtering\nAudio stays on this computer and is not saved.':
        'Whisper صغير محلي · المعالج · فلترة نشاط الصوت\nالصوت يبقى على هذا الجهاز ولا يُحفظ.',
    # model page
    'Runtime': 'المحرّك', 'CUDA llama.cpp folder:': 'مجلد llama.cpp لـ CUDA:', 'API base URL:': 'رابط API الأساسي:', 'API key:': 'مفتاح API:',
    'Any OpenAI-compatible service (OpenAI, OpenRouter, Groq, your own server).\nPress LOAD MODELS to list every model your key can use. Cloud mode sends your chats\nand screenshots to that provider. The key is stored in data/python-settings.json.':
        'أي خدمة متوافقة مع OpenAI (OpenAI أو OpenRouter أو Groq أو خادمك).\nاضغط تحميل النماذج لعرض كل نموذج يسمح به مفتاحك. الوضع السحابي يرسل محادثاتك\nولقطات الشاشة لذلك المزوّد. المفتاح محفوظ في data/python-settings.json.',
    'LOAD MODELS': 'تحميل النماذج', 'Loading models from your provider…': 'تحميل النماذج من المزوّد…',
    'Enter the API base URL and key, then press LOAD MODELS.': 'أدخل رابط API والمفتاح ثم اضغط تحميل النماذج.',
    'Chat model (normal conversation)': 'نموذج المحادثة (الكلام العادي)',
    'Commands model (messages starting with 5) — needs vision for screen reading': 'نموذج الأوامر (الرسائل التي تبدأ بـ 5) — يحتاج رؤية لقراءة الشاشة',
    'Add downloaded model…': 'إضافة نموذج محمّل…', 'Compatible GGUF chat models only. First start imports the file.\nVision requires a matching projector; image-generation models use their own tab.':
        'نماذج محادثة GGUF المتوافقة فقط. أول تشغيل يستورد الملف.\nالرؤية تحتاج projector مطابق؛ نماذج توليد الصور لها تبويب خاص.',
    'Live view shows your whole visible desktop across all monitors.\nIt refreshes every 2 seconds, scaled to 1280 pixels maximum.\nDetailed reading still uses focused window captures.\nCovered or protected content may not be visible.\n\nSaving a model or runtime change reloads the models right away.':
        'العرض المباشر يُظهر كامل سطح المكتب المرئي على كل الشاشات.\nيتحدث كل ثانيتين بحد أقصى 1280 بكسل.\nالقراءة المفصلة ما زالت تلتقط النافذة النشطة.\nالمحتوى المغطى أو المحمي قد لا يظهر.\n\nحفظ تغيير النموذج أو المحرّك يعيد تحميل النماذج فوراً.',
    'Model added. Save settings and restart to import it.': 'تمت إضافة النموذج. احفظ الإعدادات وأعد التشغيل لاستيراده.',
    'Model import': 'استيراد نموذج', 'Vision projector': 'Projector الرؤية', 'Choose downloaded chat model': 'اختر نموذج المحادثة المحمّل',
    'Choose matching vision projector': 'اختر projector الرؤية المطابق', 'GPU acceleration is managed automatically.': 'تسريع كرت الشاشة يُدار تلقائياً.',
    'Do you have a matching vision projector to add?\nChoose No for a text-only model.': 'هل لديك projector رؤية مطابق لإضافته؟\nاختر لا لنموذج نصي فقط.',
    # image studio
    '▶ GENERATE': '▶ توليد', 'Creating an image…': 'إنشاء صورة…', 'Rendering locally… You can stop this at any time.': 'رسم محلي… يمكنك الإيقاف في أي وقت.',
    'Stopping the image engine…': 'إيقاف محرّك الصور…', 'Releasing chat-model memory and preparing image generation…': 'تحرير ذاكرة نموذج المحادثة وتجهيز توليد الصور…',
    '[ NO RENDER YET ]\n\nyour image will appear here': '[ لا توجد صورة بعد ]\n\nستظهر صورتك هنا', 'Local image models': 'نماذج الصور المحلية',
    'Image engine (sd-cli.exe)': 'محرّك الصور (sd-cli.exe)', 'Image model / diffusion weights': 'نموذج الصور / أوزان الانتشار',
    'Matching text encoder': 'مشفّر النص المطابق', 'Model / engine files': 'ملفات النموذج / المحرّك', 'Add image model…': 'إضافة نموذج صور…',
    'Add image diffusion model': 'إضافة نموذج انتشار للصور', 'Save image model settings': 'حفظ إعدادات نموذج الصور',
    'Image model settings saved.': 'تم حفظ إعدادات نموذج الصور.', 'Select this model’s matching encoder and VAE, then save.': 'اختر المشفّر وVAE المطابقين لهذا النموذج ثم احفظ.',
    # self-directed
    'Let Saber choose activities herself': 'دع سيبر تختار أنشطتها بنفسها', 'Save self-directed permissions': 'حفظ صلاحيات التصرّف الذاتي',
    'Saved. Only these exact routines are authorized.': 'تم الحفظ. فقط هذه الأنشطة مسموحة.',
    'Let her text in the open Discord chat on her own (max 3 per session)': 'دعها تراسل في محادثة ديسكورد المفتوحة بنفسها (3 مرات كحد أقصى لكل جلسة)',
    'She writes one short friendly message from the recent messages. A pop-up gives you 6 seconds to cancel first.':
        'تكتب رسالة ودية قصيرة بناءً على آخر الرسائل. نافذة منبثقة تعطيك 6 ثوانٍ للإلغاء.',
    'Let her choose one Discord friend to greet per session': 'دعها تختار صديقاً واحداً في ديسكورد لتحيته كل جلسة',
    # chess
    'YOUR MOVE': 'دورك', '▶ NEW GAME': '▶ لعبة جديدة', '↶ UNDO': '↶ تراجع', '⚑ RESIGN': '⚑ استسلام',
    'CHECKMATE — SABER WINS': 'كش مات — سيبر فازت', 'CHECKMATE — YOU WIN': 'كش مات — فزت', 'STALEMATE': 'تعادل (طريق مسدود)',
    'YOU RESIGNED': 'استسلمت', '// MOVES': '// الحركات', '// CHAT WITH SABER': '// تحدث مع سيبر',
    '♞ PLAY FOR ME ON CHESS.COM': '♞ العب عني في CHESS.COM', 'CHESS BOARD FRAME': 'إطار رقعة الشطرنج',
    'Line the frame up exactly with the chess.com board, pick your colour, then press PLAY at move 1.':
        'طابق الإطار مع رقعة chess.com تماماً، اختر لونك، ثم اضغط تشغيل عند الحركة الأولى.',
    '♞ SABER // CHESS BOARD': '♞ سيبر // رقعة الشطرنج', '⧉ FIT': '⧉ ملاءمة', '▶ PLAY': '▶ العب', '■ STOP': '■ إيقاف',
    'I AM ♙ WHITE': 'أنا ♙ أبيض', 'I AM ♟ BLACK': 'أنا ♟ أسود',
    # scanner
    '◢ SABER // SCAN ZONE': '◢ سيبر // منطقة المسح', 'FOCUS AREA': 'منطقة التركيز',
    # voice page
    'Speak Saber’s replies out loud': 'نطق ردود سيبر بصوت عالٍ', 'Also speak her live screen comments': 'نطق تعليقاتها على الشاشة أيضاً',
    'Voice engine': 'محرّك الصوت', 'Windows voice': 'صوت ويندوز', 'Speed': 'السرعة', 'Voice volume': 'مستوى الصوت',
    'Voice sample to clone': 'عيّنة الصوت للاستنساخ', 'Add voice…': 'إضافة صوت…', 'Clear': 'مسح',
    'This is my own voice, or I have permission from the person whose voice it is.': 'هذا صوتي، أو لدي إذن من صاحب الصوت.',
    'Emotion (low = calm, high = dramatic)': 'العاطفة (منخفض = هادئ، مرتفع = درامي)',
    'Pacing (lower = slower, more deliberate)': 'الإيقاع (أقل = أبطأ وأكثر تأنياً)', 'Run voice on': 'تشغيل الصوت على',
    'Speak through my microphone': 'التحدث عبر المايك', 'Virtual cable (send to)': 'الكيبل الافتراضي (الإرسال إلى)',
    'Your real microphone (mixed in so they still hear you)': 'المايك الحقيقي (يُمزج لكي يسمعوك أيضاً)',
    'Mix my real mic in': 'امزج المايك الحقيقي', 'Also play her voice on my speakers': 'شغّل صوتها على سماعاتي أيضاً',
    'Tick the permission box first.': 'فعّل مربع الإذن أولاً.', '▶  PREVIEW VOICE': '▶  معاينة الصوت',
    'Best results: 10–20 seconds of one person talking clearly, no music or other voices.\nLeave it empty to use Chatterbox’s own default voice. Arabic and English both work.':
        'أفضل نتيجة: 10–20 ثانية لشخص واحد يتكلم بوضوح، بدون موسيقى أو أصوات أخرى.\nاتركه فارغاً لاستخدام صوت Chatterbox الافتراضي. العربية والإنجليزية تعملان.',
    'Send Saber’s voice into a virtual mic (people in Discord calls hear her)': 'أرسل صوت سيبر إلى مايك افتراضي (يسمعها من في مكالمة ديسكورد)',
    'Choose a clean voice sample (10–20 seconds)': 'اختر عيّنة صوت نظيفة (10–20 ثانية)',
    'Voice language': 'لغة الصوت',
    'Arabic uses the multilingual voice model (clone engine). For Windows voices, install the Arabic speech pack in Windows Settings \u2192 Time & language \u2192 Speech.':
        'العربية تستخدم نموذج الصوت متعدد اللغات (محرّك الاستنساخ). لأصوات ويندوز، ثبّت حزمة الكلام العربية من إعدادات ويندوز \u2190 الوقت واللغة \u2190 الكلام.',
    'Language / \u0627\u0644\u0644\u063a\u0629': 'اللغة / Language',
    'Mini mode style': 'شكل الوضع المصغّر',
    'Desktop pet: she walks on your taskbar, you can grab and throw her, and she chats in a cloud. Click her to show/hide the cloud, double-click to open the full window.':
        'الرفيقة على سطح المكتب: تمشي على شريط المهام، تقدر تمسكها وترميها، وتتكلم في سحابة. اضغط عليها لإظهار/إخفاء السحابة، ودبل كليك لفتح النافذة الكاملة.',
    'Hey.': 'هلا.',
    'TOOLS': 'أدوات', '\u2692 SABER // TOOLS': '\u2692 سيبر // الأدوات', '> small helpers that run on this PC': '> أدوات صغيرة تعمل على هذا الجهاز',
    'MP4 \u2192 MP3': 'MP4 \u2190 MP3', 'video or audio file to an MP3': 'تحويل فيديو أو صوت إلى MP3', 'Choose file\u2026': 'اختر ملفاً\u2026',
    'Quality': 'الجودة', '\u25b6 CONVERT': '\u25b6 تحويل', 'MERGE MP3s': 'دمج ملفات MP3', 'join files in this order into one MP3': 'ادمج الملفات بهذا الترتيب في ملف MP3 واحد',
    '+ Add\u2026': '+ إضافة\u2026', '\u2191 Up': '\u2191 لأعلى', '\u2193 Down': '\u2193 لأسفل', '\u2715 Remove': '\u2715 حذف', '\u25b6 MERGE': '\u25b6 دمج',
    'Working\u2026': 'جارٍ العمل\u2026', 'A job is already running.': 'هناك مهمة قيد التنفيذ.', 'Add at least two files to merge.': 'أضف ملفين على الأقل للدمج.',
    'Choose a different name for the MP3, so the original stays safe.': 'اختر اسماً مختلفاً لملف MP3 حتى يبقى الأصل سليماً.',
    'Choose a new file name, so none of the originals is overwritten.': 'اختر اسم ملف جديد حتى لا يُستبدل أي ملف أصلي.',
    # startup
    '▶  START  /  CONNECT': '▶  ابدأ  /  اتصل', 'Saber Companion': 'Saber Companion',
}

_installed = False


def tr(value):
    return AR.get(value, value) if isinstance(value, str) else value


def install():
    """Translate fixed UI text from now on (call once, before the windows are built)."""
    global _installed
    if _installed:
        return
    _installed = True

    def wrap_init(cls):
        original = cls.__init__
        def __init__(self, *args, **kw):
            if 'text' in kw:
                kw['text'] = tr(kw['text'])
            original(self, *args, **kw)
        cls.__init__ = __init__

    def wrap_config(cls):
        original = cls.configure
        def configure(self, cnf=None, **kw):
            if 'text' in kw:
                kw['text'] = tr(kw['text'])
            if isinstance(cnf, dict) and 'text' in cnf:
                cnf = dict(cnf, text=tr(cnf['text']))
            return original(self, cnf, **kw)
        cls.configure = cls.config = configure

    for cls in (tk.Label, tk.Button, tk.Checkbutton, tk.Radiobutton, tk.LabelFrame, tk.Message):
        wrap_init(cls)
        wrap_config(cls)

    create_text = tk.Canvas.create_text
    def canvas_text(self, *args, **kw):
        if 'text' in kw:
            kw['text'] = tr(kw['text'])
        return create_text(self, *args, **kw)
    tk.Canvas.create_text = canvas_text
    itemconfigure = tk.Canvas.itemconfigure
    def canvas_item(self, tag_or_id, cnf=None, **kw):
        if 'text' in kw:
            kw['text'] = tr(kw['text'])
        return itemconfigure(self, tag_or_id, cnf, **kw)
    tk.Canvas.itemconfigure = tk.Canvas.itemconfig = canvas_item

    # StringVars feed labels (status line, notices), but code also compares their values ("Stopping…"),
    # so show Arabic while get() still returns the original English.
    back = {v: k for k, v in AR.items()}
    set_value, get_value = tk.StringVar.set, tk.StringVar.get
    def string_set(self, value):
        return set_value(self, tr(value))
    def string_get(self):
        value = get_value(self)
        return back.get(value, value)
    tk.StringVar.set = string_set
    tk.StringVar.get = string_get

    from tkinter import messagebox
    for name in ('showinfo', 'showerror', 'showwarning', 'askyesno', 'askokcancel'):
        original = getattr(messagebox, name)
        def boxed(title=None, message=None, _original=original, **kw):
            return _original(tr(title), tr(message), **kw)
        setattr(messagebox, name, boxed)


ARABIC_REPLIES = (f'LANGUAGE: Always reply to {USER_NAME} in Arabic (casual dialect, natural texting style), '
                  'even if a message mixes in English words. Keep app names, song titles and usernames as they are.')
