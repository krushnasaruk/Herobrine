import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

const languages = {'mr': 'मराठी', 'hi': 'हिन्दी', 'en': 'English'};

/// The phone's language if the app speaks it, until the user chooses one.
String phoneLanguage() {
  final code = WidgetsBinding.instance.platformDispatcher.locale.languageCode;
  return languages.containsKey(code) ? code : 'en';
}

class LanguagePreference extends ValueNotifier<String?> {
  LanguagePreference() : super(null);

  static const _storage = FlutterSecureStorage();
  static const _key = 'language';

  Future<void> restore() async {
    final saved = await _storage.read(key: _key);
    if (languages.containsKey(saved)) value = saved;
  }

  Future<void> select(String code) async {
    await _storage.write(key: _key, value: code);
    value = code;
  }
}

extension AppLanguage on BuildContext {
  String get language => Localizations.localeOf(this).languageCode;

  String t(String english, [Object? value]) => translate(language, english, value);
}

String translate(String language, String english, [Object? value]) {
  final translation = _translations[english];
  final text =
      switch (language) {
        'mr' => translation?.mr,
        'hi' => translation?.hi,
        _ => null,
      } ??
      english;
  return value == null ? text : text.replaceFirst('{}', value.toString());
}

// Display labels only. API identifiers and citizen-entered text stay in their original form.
const _translations = <String, ({String mr, String hi})>{
  'Potholes near the bus stand': (mr: 'बसस्थानकाजवळ खड्डे', hi: 'बस स्टैंड के पास गड्ढे'),
  'Rain fills two deep potholes at the turn. Riders have to swerve into traffic.': (
    mr: 'वळणावरच्या दोन खोल खड्ड्यांत पाणी साचते. दुचाकीस्वारांना वाहतुकीतून वळसा घ्यावा लागतो.',
    hi: 'मोड़ पर दो गहरे गड्ढों में पानी भर जाता है। बाइक चालकों को ट्रैफ़िक के बीच से निकलना पड़ता है।',
  ),
  'The larger one is right by the crossing.': (
    mr: 'मोठा खड्डा रस्ता ओलांडण्याच्या जागेजवळच आहे.',
    hi: 'बड़ा गड्ढा सड़क पार करने की जगह के पास ही है।',
  ),
  'It gets hard to see after sunset.': (
    mr: 'संध्याकाळी तो दिसत नाही.',
    hi: 'शाम के बाद यह दिखाई नहीं देता।',
  ),
  'Water leaking by the market': (mr: 'बाजाराजवळ पाण्याची गळती', hi: 'बाज़ार के पास पानी का रिसाव'),
  'A pipe beside the vegetable stalls has been leaking since Monday. Water is pooling across the footpath.':
      (
        mr: 'भाजीबाजाराजवळ सोमवारपासून पाइप गळत आहे. पदपथावर पाणी साचले आहे.',
        hi: 'सब्ज़ी मंडी के पास सोमवार से पाइप लीक हो रहा है। फुटपाथ पर पानी जमा है।',
      ),
  'The flow is strongest in the morning.': (
    mr: 'सकाळी गळती जास्त होते.',
    hi: 'सुबह ज़्यादा पानी बहता है।',
  ),
  'Dark lane outside the school': (
    mr: 'शाळेबाहेरील गल्लीत अंधार',
    hi: 'स्कूल के बाहर गली में अँधेरा',
  ),
  'Three streetlights have been off for a week. Children walk home from evening classes in the dark.':
      (
        mr: 'आठवडाभर तीन पथदिवे बंद आहेत. संध्याकाळच्या वर्गानंतर मुले अंधारात घरी जातात.',
        hi: 'एक हफ़्ते से तीन स्ट्रीट लाइट बंद हैं। बच्चे शाम की कक्षा के बाद अँधेरे में घर जाते हैं।',
      ),
  'The light at the gate is out too.': (
    mr: 'प्रवेशद्वाराजवळचा दिवाही बंद आहे.',
    hi: 'गेट की लाइट भी बंद है।',
  ),
  'Please check the whole lane.': (
    mr: 'कृपया संपूर्ण गल्ली तपासा.',
    hi: 'कृपया पूरी गली की जाँच करें।',
  ),
  'Waste piling up by the park': (mr: 'उद्यानाजवळ कचऱ्याचा ढीग', hi: 'पार्क के पास कचरे का ढेर'),
  'The collection truck missed our lane twice. The bins at the park entrance are overflowing.': (
    mr: 'आमच्या गल्लीत दोनदा कचरा गाडी आली नाही. उद्यानाच्या प्रवेशाजवळच्या कुंड्या भरून वाहत आहेत.',
    hi: 'हमारी गली में दो बार कचरा गाड़ी नहीं आई। पार्क के गेट पर डिब्बे भर गए हैं।',
  ),
  'The smell reaches the playground.': (
    mr: 'खेळाच्या मैदानापर्यंत दुर्गंधी येते.',
    hi: 'खेल के मैदान तक बदबू आ रही है।',
  ),
  'Blocked drain on Station Road': (
    mr: 'स्टेशन रस्त्यावर तुंबलेले गटार',
    hi: 'स्टेशन रोड पर बंद नाली',
  ),
  'Leaves and mud are blocking the drain. Even light rain sends water into the shops.': (
    mr: 'पाने आणि चिखलामुळे गटार तुंबले आहे. थोड्या पावसातही दुकानांत पाणी शिरते.',
    hi: 'पत्तों और कीचड़ से नाली बंद है। हल्की बारिश में भी दुकानों में पानी घुसता है।',
  ),
  'Water was still there this morning.': (
    mr: 'आज सकाळीही पाणी साचले होते.',
    hi: 'आज सुबह भी पानी जमा था।',
  ),
  'Home': (mr: 'मुख्यपृष्ठ', hi: 'होम'),
  'Top': (mr: 'लोकप्रिय', hi: 'लोकप्रिय'),
  'Report': (mr: 'तक्रार करा', hi: 'शिकायत करें'),
  'Mine': (mr: 'माझ्या तक्रारी', hi: 'मेरी शिकायतें'),
  'Account': (mr: 'खाते', hi: 'खाता'),
  'Language': (mr: 'भाषा', hi: 'भाषा'),
  'Sign out': (mr: 'बाहेर पडा', hi: 'साइन आउट करें'),
  'Your area': (mr: 'तुमचा परिसर', hi: 'आपका क्षेत्र'),
  'Change': (mr: 'बदला', hi: 'बदलें'),
  'Change area': (mr: 'परिसर बदला', hi: 'क्षेत्र बदलें'),
  'About TakrarSetu': (mr: 'तक्रारसेतूबद्दल', hi: 'तक्रारसेतु के बारे में'),
  'A prototype for Nanded district with sample data. It is not a government service.': (
    mr: 'नांदेड जिल्ह्यासाठी नमुना माहिती असलेले प्रात्यक्षिक. ही सरकारी सेवा नाही.',
    hi: 'नांदेड़ ज़िले के लिए नमूना डेटा वाला ऐप। यह सरकारी सेवा नहीं है।',
  ),
  'Open-source licences': (mr: 'मुक्त स्रोत परवाने', hi: 'ओपन सोर्स लाइसेंस'),
  'Photo credits': (mr: 'छायाचित्रांचे श्रेय', hi: 'फ़ोटो का श्रेय'),
  'Save my area': (mr: 'परिसर जतन करा', hi: 'क्षेत्र सहेजें'),
  'Where do you live?': (mr: 'तुम्ही कुठे राहता?', hi: 'आप कहाँ रहते हैं?'),
  'You will see and vote on complaints from this place. You can change it later.': (
    mr: 'या भागातील तक्रारी तुम्हाला दिसतील आणि त्यांवर मत देता येईल. नंतर परिसर बदलता येईल.',
    hi: 'इस क्षेत्र की शिकायतें देख सकेंगे और उन पर वोट दे सकेंगे। क्षेत्र बाद में बदल सकते हैं।',
  ),
  'Taluka or municipal body': (mr: 'तालुका किंवा नगरपालिका', hi: 'तहसील या नगरपालिका'),
  'Choose from the list': (mr: 'यादीतून निवडा', hi: 'सूची से चुनें'),
  'Village, town or ward': (mr: 'गाव, शहर किंवा प्रभाग', hi: 'गाँव, शहर या वार्ड'),
  'Village or town': (mr: 'गाव किंवा शहर', hi: 'गाँव या शहर'),
  'Choose this if your place is not listed': (
    mr: 'तुमचे ठिकाण यादीत नसल्यास हा पर्याय निवडा',
    hi: 'आपकी जगह सूची में न हो तो इसे चुनें',
  ),
  'All of {}': (mr: 'संपूर्ण {}', hi: 'पूरा {}'),
  'All of {} taluka': (mr: 'संपूर्ण {} तालुका', hi: 'पूरी {} तहसील'),
  'Citizen 1': (mr: 'नागरिक १', hi: 'नागरिक १'),
  'Citizen 2': (mr: 'नागरिक २', hi: 'नागरिक २'),
  'Citizen 3': (mr: 'नागरिक ३', hi: 'नागरिक ३'),
  'Bhokar Town, has sent complaints': (
    mr: 'भोकर शहर, तक्रारी केल्या आहेत',
    hi: 'भोकर शहर, शिकायतें भेजी हैं',
  ),
  'Bhokar Town, a neighbour who can vote': (
    mr: 'भोकर शहर, मत देऊ शकणारे शेजारी',
    hi: 'भोकर शहर, वोट देने वाले पड़ोसी',
  ),
  'Another village': (mr: 'दुसरे गाव', hi: 'दूसरा गाँव'),
  'See what your village needs fixed': (
    mr: 'तुमच्या गावातील समस्या पाहा',
    hi: 'अपने गाँव की समस्याएँ देखें',
  ),
  'Report a problem in Marathi, Hindi or English. Neighbours vote on what matters most.': (
    mr: 'मराठी, हिंदी किंवा इंग्रजीत तक्रार करा. शेजारी महत्त्वाच्या समस्यांवर मत देतात.',
    hi: 'मराठी, हिंदी या अंग्रेज़ी में शिकायत करें। पड़ोसी ज़रूरी समस्याओं पर वोट देते हैं।',
  ),
  'Create account': (mr: 'खाते तयार करा', hi: 'खाता बनाएँ'),
  'Sign in': (mr: 'प्रवेश करा', hi: 'साइन इन करें'),
  'Developer sign-in': (mr: 'चाचणी प्रवेश', hi: 'टेस्ट साइन इन'),
  'Prototype with sample data. Not a government service.': (
    mr: 'नमुना माहितीचे प्रात्यक्षिक. ही सरकारी सेवा नाही.',
    hi: 'नमूना डेटा वाला ऐप। यह सरकारी सेवा नहीं है।',
  ),
  'Sign in as a test citizen': (mr: 'चाचणीसाठी नागरिक निवडा', hi: 'टेस्ट के लिए नागरिक चुनें'),
  'Enter your username.': (mr: 'वापरकर्तानाव टाका.', hi: 'यूज़रनेम दर्ज करें।'),
  'Use 3 to 32 English letters or digits, starting with a letter.': (
    mr: '३ ते ३२ इंग्रजी अक्षरे किंवा अंक वापरा. सुरुवात अक्षराने करा.',
    hi: '३ से ३२ अंग्रेज़ी अक्षर या अंक लिखें। शुरुआत अक्षर से करें।',
  ),
  'Enter your 10-digit mobile number.': (
    mr: 'तुमचा १० अंकी मोबाइल क्रमांक टाका.',
    hi: 'अपना १० अंकों का मोबाइल नंबर दर्ज करें।',
  ),
  'Enter your password.': (mr: 'पासवर्ड टाका.', hi: 'पासवर्ड दर्ज करें।'),
  'Use at least 8 characters.': (mr: 'किमान ८ अक्षरे वापरा.', hi: 'कम से कम ८ अक्षर लिखें।'),
  'Create your account': (mr: 'तुमचे खाते तयार करा', hi: 'अपना खाता बनाएँ'),
  'Welcome back': (mr: 'पुन्हा स्वागत आहे', hi: 'फिर से स्वागत है'),
  'Neighbours never see your username or number.': (
    mr: 'शेजाऱ्यांना तुमचे वापरकर्तानाव किंवा क्रमांक दिसत नाही.',
    hi: 'पड़ोसियों को आपका यूज़रनेम या नंबर नहीं दिखता।',
  ),
  'Sign in to vote and follow your complaints.': (
    mr: 'मत देण्यासाठी आणि तक्रारींची स्थिती पाहण्यासाठी प्रवेश करा.',
    hi: 'वोट देने और अपनी शिकायतों की स्थिति देखने के लिए साइन इन करें।',
  ),
  'Username': (mr: 'वापरकर्तानाव', hi: 'यूज़रनेम'),
  'Mobile number': (mr: 'मोबाइल क्रमांक', hi: 'मोबाइल नंबर'),
  'Complaints you make by phone call from this number appear in the app.': (
    mr: 'या क्रमांकावरून फोन करून केलेल्या तक्रारी ॲपमध्ये दिसतील.',
    hi: 'इस नंबर से फ़ोन करके की गई शिकायतें ऐप में दिखेंगी।',
  ),
  'Password': (mr: 'पासवर्ड', hi: 'पासवर्ड'),
  'At least 8 characters': (mr: 'किमान ८ अक्षरे', hi: 'कम से कम ८ अक्षर'),
  'Show password': (mr: 'पासवर्ड दाखवा', hi: 'पासवर्ड दिखाएँ'),
  'Hide password': (mr: 'पासवर्ड लपवा', hi: 'पासवर्ड छिपाएँ'),
  'Forgot your password?': (mr: 'पासवर्ड विसरलात?', hi: 'पासवर्ड भूल गए?'),
  'If this address has an account, we sent it a link to choose a new password.': (
    mr: 'या पत्त्यावर खाते असेल, तर नवीन पासवर्ड निवडण्याची लिंक पाठवली आहे.',
    hi: 'अगर इस पते पर खाता है, तो हमने नया पासवर्ड चुनने का लिंक भेज दिया है।',
  ),
  'A username has no email address to send a link to. Ask the TakrarSetu team for help.': (
    mr: 'वापरकर्तानावाला लिंक पाठवण्यासाठी ईमेल पत्ता नाही. तक्रारसेतू टीमची मदत घ्या.',
    hi: 'यूज़रनेम के साथ कोई ईमेल पता नहीं है, इसलिए लिंक नहीं भेजा जा सकता। तक्रारसेतु टीम से मदद लें।',
  ),
  'Too many wrong tries. Wait a few minutes.': (
    mr: 'खूप वेळा चुकीचा प्रयत्न झाला. काही मिनिटे थांबा.',
    hi: 'बहुत बार गलत कोशिश हुई। कुछ मिनट रुकें।',
  ),
  'Close': (mr: 'बंद करा', hi: 'बंद करें'),
  'I already have an account': (mr: 'माझे खाते आधीच आहे', hi: 'मेरा खाता पहले से है'),
  'Create an account': (mr: 'नवीन खाते तयार करा', hi: 'नया खाता बनाएँ'),
  'This username is taken. Sign in or choose another.': (
    mr: 'हे वापरकर्तानाव आधीच घेतले आहे. प्रवेश करा किंवा दुसरे निवडा.',
    hi: 'यह यूज़रनेम पहले से लिया गया है। साइन इन करें या दूसरा चुनें।',
  ),
  'Cannot reach TakrarSetu': (
    mr: 'तक्रारसेतूशी संपर्क होत नाही',
    hi: 'तक्रारसेतु से संपर्क नहीं हो रहा',
  ),
  'This did not work': (mr: 'प्रयत्न अयशस्वी झाला', hi: 'कोशिश विफल रही'),
  'Check your connection and try again. The TakrarSetu server may be unavailable.': (
    mr: 'जोडणी तपासून पुन्हा प्रयत्न करा. तक्रारसेतूचा सर्व्हर तात्पुरता बंद असू शकतो.',
    hi: 'कनेक्शन जाँचकर फिर कोशिश करें। तक्रारसेतु का सर्वर उपलब्ध नहीं हो सकता है।',
  ),
  'The server has a problem. Try again in a few minutes.': (
    mr: 'सर्व्हरमध्ये अडचण आहे. काही मिनिटांनी पुन्हा प्रयत्न करा.',
    hi: 'सर्वर में समस्या है। कुछ मिनट बाद फिर कोशिश करें।',
  ),
  'Too many requests from this network. Wait a minute.': (
    mr: 'या नेटवर्कवरून अनेक विनंत्या आल्या आहेत. एक मिनिट थांबा.',
    hi: 'इस नेटवर्क से बहुत अनुरोध आए हैं। एक मिनट रुकें।',
  ),
  'Try again': (mr: 'पुन्हा प्रयत्न करा', hi: 'फिर कोशिश करें'),
  'Back': (mr: 'मागे', hi: 'वापस'),
  'Photo of the problem': (mr: 'समस्येचा फोटो', hi: 'समस्या की फ़ोटो'),
  'Photo not available': (mr: 'फोटो उपलब्ध नाही', hi: 'फ़ोटो उपलब्ध नहीं है'),
  'Could not load more. Try again': (
    mr: 'आणखी तक्रारी दिसत नाहीत. पुन्हा प्रयत्न करा',
    hi: 'और शिकायतें नहीं मिलीं। फिर कोशिश करें',
  ),
  'All villages and towns': (mr: 'सर्व गावे आणि शहरे', hi: 'सभी गाँव और शहर'),
  'No public complaints here yet': (
    mr: 'येथे अजून सार्वजनिक तक्रारी नाहीत',
    hi: 'यहाँ अभी कोई सार्वजनिक शिकायत नहीं है',
  ),
  'When someone in {} shares a problem, it appears here and you can vote on it.': (
    mr: '{} येथील सार्वजनिक तक्रारी इथे दिसतील. त्यांवर तुम्ही मत देऊ शकता.',
    hi: '{} की सार्वजनिक शिकायतें यहाँ दिखेंगी। आप उन पर वोट दे सकेंगे।',
  ),
  'Report the first problem': (mr: 'पहिली तक्रार करा', hi: 'पहली शिकायत करें'),
  'Your complaint': (mr: 'तुमची तक्रार', hi: 'आपकी शिकायत'),
  'votes': (mr: 'मते', hi: 'वोट'),
  'Upvote': (mr: 'समर्थन', hi: 'समर्थन'),
  'Downvote': (mr: 'विरोध', hi: 'विरोध'),
  'Upvoted': (mr: 'समर्थन केले', hi: 'समर्थन दिया'),
  'Downvoted': (mr: 'विरोध केला', hi: 'विरोध किया'),
  '{} points': (mr: '{} गुण', hi: '{} अंक'),
  'No votes yet': (mr: 'अजून मते नाहीत', hi: 'अभी कोई वोट नहीं'),
  'Upvote a complaint on the Home page and it appears here.': (
    mr: 'मुख्यपृष्ठावरील तक्रारीला समर्थन दिल्यावर ती येथे दिसेल.',
    hi: 'होम पर किसी शिकायत का समर्थन करें। वह यहाँ दिखेगी।',
  ),
  'Show more': (mr: 'आणखी दाखवा', hi: 'और दिखाएँ'),
  'Top in {}': (mr: '{} मधील लोकप्रिय तक्रारी', hi: '{} की प्रमुख शिकायतें'),
  'Open complaints with the most support': (
    mr: 'सर्वाधिक समर्थन असलेल्या प्रलंबित तक्रारी',
    hi: 'सबसे अधिक समर्थन वाली लंबित शिकायतें',
  ),
  'Today': (mr: 'आज', hi: 'आज'),
  'Yesterday': (mr: 'काल', hi: 'कल'),
  '{} days ago': (mr: '{} दिवसांपूर्वी', hi: '{} दिन पहले'),
  'Received': (mr: 'प्राप्त झाली', hi: 'प्राप्त हुई'),
  'With department': (mr: 'विभागाकडे', hi: 'विभाग के पास'),
  'Fix proposed': (mr: 'उपाय सुचवला', hi: 'समाधान प्रस्तावित'),
  'Resolved': (mr: 'निकाली निघाली', hi: 'समाधान हुआ'),
  'Closed': (mr: 'बंद', hi: 'बंद'),
  'Reopened': (mr: 'पुन्हा उघडली', hi: 'फिर खोली गई'),
  'Flag photo': (mr: 'फोटो नोंदवा', hi: 'फ़ोटो रिपोर्ट करें'),
  'The reporter and the exact place are hidden.': (
    mr: 'तक्रारदाराची ओळख आणि नेमके ठिकाण लपवले आहे.',
    hi: 'शिकायतकर्ता की पहचान और सटीक जगह छिपाई गई है।',
  ),
  'Reported': (mr: 'नोंद केली', hi: 'दर्ज किया'),
  'Department': (mr: 'विभाग', hi: 'विभाग'),
  'Not chosen yet': (mr: 'अजून निवडलेला नाही', hi: 'अभी तय नहीं'),
  'Flag this photo?': (mr: 'या फोटोबद्दल कळवायचे का?', hi: 'इस फ़ोटो को रिपोर्ट करें?'),
  'Flag it if it shows a face, a number plate or something that should not be public. An officer decides whether to hide it.':
      (
        mr: 'चेहरा, वाहन क्रमांक किंवा खाजगी माहिती दिसत असल्यास कळवा. फोटो लपवायचा का हे अधिकारी ठरवतील.',
        hi: 'चेहरा, नंबर प्लेट या निजी जानकारी दिखे तो रिपोर्ट करें। अधिकारी तय करेंगे कि फ़ोटो छिपानी है या नहीं।',
      ),
  'Cancel': (mr: 'रद्द करा', hi: 'रद्द करें'),
  'Thank you. An officer will check this photo.': (
    mr: 'धन्यवाद. अधिकारी हा फोटो तपासतील.',
    hi: 'धन्यवाद। अधिकारी इस फ़ोटो की जाँच करेंगे।',
  ),
  'Is this a real problem here?': (
    mr: 'येथे खरोखर ही समस्या आहे का?',
    hi: 'क्या यहाँ सच में यह समस्या है?',
  ),
  'Votes help officers choose what to fix first. They never close a complaint.': (
    mr: 'मतांमुळे अधिकाऱ्यांना प्राधान्य ठरवता येते. मतांवरून तक्रार बंद होत नाही.',
    hi: 'वोट से अधिकारियों को प्राथमिकता तय करने में मदद मिलती है। वोट से शिकायत बंद नहीं होती।',
  ),
  'This is your complaint, so you cannot vote on it.': (
    mr: 'स्वतःच्या तक्रारीवर मत देता येत नाही.',
    hi: 'अपनी शिकायत पर वोट नहीं दे सकते।',
  ),
  'Voting has ended because the complaint is finished.': (
    mr: 'तक्रार पूर्ण झाल्याने मतदान संपले आहे.',
    hi: 'शिकायत पूरी होने से मतदान समाप्त हो गया है।',
  ),
  'My complaints': (mr: 'माझ्या तक्रारी', hi: 'मेरी शिकायतें'),
  'Current': (mr: 'चालू', hi: 'वर्तमान'),
  'Past': (mr: 'मागील', hi: 'पिछली'),
  'No open complaints': (mr: 'प्रलंबित तक्रारी नाहीत', hi: 'कोई लंबित शिकायत नहीं'),
  'Nothing finished yet': (
    mr: 'अजून कोणतीही तक्रार पूर्ण झाली नाही',
    hi: 'अभी कोई शिकायत पूरी नहीं हुई',
  ),
  'Sent': (mr: 'पाठवली', hi: 'भेजी गई'),
  'Fix proposed. Your answer is needed.': (
    mr: 'उपाय सुचवला आहे. तुमचे उत्तर हवे आहे.',
    hi: 'समाधान प्रस्तावित है। आपका जवाब चाहिए।',
  ),
  'The officer asked a question. Your answer is needed.': (
    mr: 'अधिकाऱ्यांनी प्रश्न विचारला आहे. उत्तर द्या.',
    hi: 'अधिकारी ने सवाल पूछा है। जवाब दें।',
  ),
  'Fix due by': (mr: 'निराकरणाची मुदत', hi: 'समाधान की समय सीमा'),
  'Your problem is solved': (mr: 'तुमची समस्या सोडवली आहे', hi: 'आपकी समस्या हल हो गई'),
  'See what was done and answer': (
    mr: 'काय केले ते पाहा आणि उत्तर द्या',
    hi: 'क्या किया गया देखें और जवाब दें',
  ),
  'Is it fixed?': (mr: 'समस्या सुटली का?', hi: 'समस्या हल हुई?'),
  'Answer the question': (mr: 'उत्तर द्या', hi: 'जवाब दें'),
  'on the same day': (mr: 'त्याच दिवशी', hi: 'उसी दिन'),
  'in {}': (mr: '{} दिवसांत', hi: '{} दिन में'),
  ', after you reopened it': (mr: ', तुम्ही पुन्हा उघडल्यानंतर', hi: ', आपके दोबारा खोलने के बाद'),
  'Answer the officer': (mr: 'अधिकाऱ्यांना उत्तर द्या', hi: 'अधिकारी को जवाब दें'),
  'The officer needs more information.': (
    mr: 'अधिकाऱ्यांना अधिक माहिती हवी आहे.',
    hi: 'अधिकारी को और जानकारी चाहिए।',
  ),
  'Send answer': (mr: 'उत्तर पाठवा', hi: 'जवाब भेजें'),
  'What is still wrong?': (mr: 'कोणती समस्या अजून आहे?', hi: 'अभी भी क्या समस्या है?'),
  'We send this to the department and reopen the complaint.': (
    mr: 'हे विभागाला पाठवून तक्रार पुन्हा उघडू.',
    hi: 'इसे विभाग को भेजकर शिकायत फिर खोलेंगे।',
  ),
  'Reopen the complaint': (mr: 'तक्रार पुन्हा उघडा', hi: 'शिकायत फिर खोलें'),
  'You confirmed the fix': (mr: 'तुम्ही निराकरणाची पुष्टी केली', hi: 'आपने समाधान की पुष्टि की'),
  'Place': (mr: 'ठिकाण', hi: 'जगह'),
  'Support': (mr: 'समर्थन', hi: 'समर्थन'),
  'Attach photo': (mr: 'फोटो जोडा', hi: 'फ़ोटो जोड़ें'),
  'Post to public': (mr: 'सर्वांना दाखवा', hi: 'सबको दिखाएँ'),
  'Keep it private': (mr: 'खाजगी ठेवा', hi: 'निजी रखें'),
  'Neighbours will see this photo.': (
    mr: 'हा फोटो शेजाऱ्यांना दिसेल.',
    hi: 'यह फ़ोटो पड़ोसियों को दिखेगी।',
  ),
  'Your name, number and the exact place stay hidden. You cannot undo this.': (
    mr: 'तुमचे नाव, क्रमांक आणि नेमके ठिकाण लपलेले राहील. हे नंतर बदलता येणार नाही.',
    hi: 'आपका नाम, नंबर और सटीक जगह छिपी रहेगी। इसे बाद में बदला नहीं जा सकता।',
  ),
  'Private, not in the area feed': (
    mr: 'खाजगी, परिसरात दिसत नाही',
    hi: 'निजी, क्षेत्र की फ़ीड में नहीं',
  ),
  'What you wrote': (mr: 'तुम्ही लिहिलेला मजकूर', hi: 'आपने जो लिखा'),
  'Updates': (mr: 'ताजी माहिती', hi: 'अपडेट'),
  'Is the problem fixed?': (mr: 'समस्या सुटली आहे का?', hi: 'क्या समस्या हल हो गई?'),
  'What the department did': (mr: 'विभागाने काय केले', hi: 'विभाग ने क्या किया'),
  'Please look at the place first. If you say no, we ask why and reopen it.': (
    mr: 'आधी जागेवर जाऊन पाहा. नाही म्हटल्यास कारण विचारून तक्रार पुन्हा उघडू.',
    hi: 'पहले जगह पर जाकर देखें। मना करने पर कारण पूछकर शिकायत फिर खोलेंगे।',
  ),
  'Yes, it is fixed': (mr: 'हो, समस्या सुटली', hi: 'हाँ, हल हो गई'),
  'No, it is not fixed': (mr: 'नाही, समस्या सुटली नाही', hi: 'नहीं, हल नहीं हुई'),
  'Your answer': (mr: 'तुमचे उत्तर', hi: 'आपका जवाब'),
  'Write at least {} characters.': (mr: 'किमान {} अक्षरे लिहा.', hi: 'कम से कम {} अक्षर लिखें।'),
  'The officer asked a question': (mr: 'अधिकाऱ्यांनी प्रश्न विचारला', hi: 'अधिकारी ने सवाल पूछा'),
  'You answered': (mr: 'तुम्ही उत्तर दिले', hi: 'आपने जवाब दिया'),
  'You said it is not fixed': (
    mr: 'तुम्ही समस्या सुटली नसल्याचे सांगितले',
    hi: 'आपने बताया कि समस्या हल नहीं हुई',
  ),
  'Sent to a senior officer': (mr: 'वरिष्ठ अधिकाऱ्यांकडे पाठवले', hi: 'वरिष्ठ अधिकारी को भेजा'),
  'Update': (mr: 'नवी माहिती', hi: 'अपडेट'),
  'Report a problem': (mr: 'तक्रार करा', hi: 'शिकायत करें'),
  'The camera did not work. Try again.': (
    mr: 'कॅमेरा चालला नाही. पुन्हा प्रयत्न करा.',
    hi: 'कैमरा नहीं चला। फिर कोशिश करें।',
  ),
  'Take a photo of the problem': (mr: 'समस्येचा फोटो घ्या', hi: 'समस्या की फ़ोटो लें'),
  'Take photo': (mr: 'फोटो घ्या', hi: 'फ़ोटो लें'),
  'Stand at the problem. No gallery photos.': (
    mr: 'घटनास्थळी फोटो घ्या. गॅलरीतील फोटो चालणार नाहीत.',
    hi: 'मौके पर फ़ोटो लें। गैलरी की फ़ोटो स्वीकार नहीं हैं।',
  ),
  'Finding your location…': (mr: 'ठिकाण शोधत आहोत…', hi: 'आपकी जगह ढूँढ रहे हैं…'),
  'This phone is using a fake location. Turn it off to continue.': (
    mr: 'फोनवर बनावट स्थान सुरू आहे. पुढे जाण्यासाठी ते बंद करा.',
    hi: 'फ़ोन पर नकली लोकेशन चालू है। आगे बढ़ने के लिए इसे बंद करें।',
  ),
  'Location is only within {} m. Go outside, or allow exact location in settings.': (
    mr: 'स्थानाची अचूकता {} मी. आहे. बाहेर जा किंवा सेटिंग्जमध्ये अचूक स्थानाला परवानगी द्या.',
    hi: 'लोकेशन की सटीकता {} मी. है। बाहर जाएँ या सेटिंग में सटीक लोकेशन की अनुमति दें।',
  ),
  'Location found, within {} m': (
    mr: 'स्थान मिळाले, {} मी.च्या आत',
    hi: 'लोकेशन मिली, {} मी. के भीतर',
  ),
  'The camera did not start': (mr: 'कॅमेरा सुरू झाला नाही', hi: 'कैमरा शुरू नहीं हुआ'),
  'Close other apps that use the camera, then try again.': (
    mr: 'कॅमेरा वापरणारे इतर ॲप बंद करून पुन्हा प्रयत्न करा.',
    hi: 'कैमरा इस्तेमाल करने वाले दूसरे ऐप बंद करके फिर कोशिश करें।',
  ),
  'Turn on camera and location': (mr: 'कॅमेरा आणि स्थान सुरू करा', hi: 'कैमरा और लोकेशन चालू करें'),
  'We need a photo taken at the problem, with its location. This helps officers find it and stops false complaints.':
      (
        mr: 'स्थानासह घटनास्थळाचा फोटो हवा आहे. यामुळे अधिकाऱ्यांना जागा सापडते आणि खोट्या तक्रारी टळतात.',
        hi: 'लोकेशन के साथ मौके की फ़ोटो चाहिए। इससे अधिकारी जगह ढूँढ पाते हैं और झूठी शिकायतें रुकती हैं।',
      ),
  'Open phone settings': (mr: 'फोन सेटिंग्ज उघडा', hi: 'फ़ोन सेटिंग खोलें'),
  'Not now': (mr: 'आत्ता नको', hi: 'अभी नहीं'),
  'The photo you just took': (mr: 'आत्ताच घेतलेला फोटो', hi: 'अभी ली गई फ़ोटो'),
  'Is the problem clear?': (mr: 'समस्या स्पष्ट दिसते का?', hi: 'क्या समस्या साफ़ दिखती है?'),
  'Taken': (mr: 'वेळ', hi: 'समय'),
  'Location': (mr: 'स्थान', hi: 'स्थान'),
  'Accuracy': (mr: 'अचूकता', hi: 'सटीकता'),
  'Within {} m': (mr: '{} मी.च्या आत', hi: '{} मी. के भीतर'),
  'Neighbours see the photo if you share the complaint. Only officers see the location.': (
    mr: 'तक्रार सार्वजनिक केल्यास शेजाऱ्यांना फोटो दिसेल. स्थान फक्त अधिकाऱ्यांना दिसेल.',
    hi: 'शिकायत साझा करने पर पड़ोसी फ़ोटो देखेंगे। लोकेशन केवल अधिकारियों को दिखेगी।',
  ),
  'Use this photo': (mr: 'हा फोटो वापरा', hi: 'यह फ़ोटो लें'),
  'Take it again': (mr: 'पुन्हा फोटो घ्या', hi: 'फिर फ़ोटो लें'),
  'Choose the type of problem.': (mr: 'समस्येचा प्रकार निवडा.', hi: 'समस्या का प्रकार चुनें।'),
  'Take a photo of the problem.': (mr: 'समस्येचा फोटो घ्या.', hi: 'समस्या की फ़ोटो लें।'),
  'Write at least 10 characters.': (mr: 'किमान १० अक्षरे लिहा.', hi: 'कम से कम १० अक्षर लिखें।'),
  'Write where it happened.': (mr: 'घटनेचे ठिकाण लिहा.', hi: 'घटना की जगह लिखें।'),
  'Continue': (mr: 'पुढे जा', hi: 'आगे बढ़ें'),
  'Preview': (mr: 'पूर्वदृश्य', hi: 'पूर्वावलोकन'),
  'Type of problem': (mr: 'समस्येचा प्रकार', hi: 'समस्या का प्रकार'),
  'Choose': (mr: 'निवडा', hi: 'चुनें'),
  'What is wrong?': (mr: 'समस्या काय आहे?', hi: 'समस्या क्या है?'),
  'Write only what the officer needs to know': (
    mr: 'अधिकाऱ्यांना आवश्यक तेवढेच लिहा',
    hi: 'अधिकारी के लिए ज़रूरी जानकारी ही लिखें',
  ),
  'Write in Marathi, Hindi or English': (
    mr: 'मराठी, हिंदी किंवा इंग्रजीत लिहा',
    hi: 'मराठी, हिंदी या अंग्रेज़ी में लिखें',
  ),
  'Exact place': (mr: 'नेमके ठिकाण', hi: 'सटीक जगह'),
  'Where did it happen?': (mr: 'घटना कुठे घडली?', hi: 'घटना कहाँ हुई?'),
  'How urgent is it?': (mr: 'किती तातडीचे आहे?', hi: 'कितनी जल्दी कार्रवाई चाहिए?'),
  'Low': (mr: 'कमी', hi: 'कम'),
  'Normal': (mr: 'सामान्य', hi: 'सामान्य'),
  'High': (mr: 'जास्त', hi: 'अधिक'),
  'Urgent': (mr: 'तातडीचे', hi: 'तत्काल'),
  'Not shown in the area feed': (mr: 'परिसरात दिसणार नाही', hi: 'क्षेत्र की फ़ीड में नहीं दिखेगी'),
  'Show in my area feed': (mr: 'माझ्या परिसरात दाखवा', hi: 'मेरे क्षेत्र की फ़ीड में दिखाएँ'),
  'Always private. No photo needed.': (
    mr: 'नेहमी खाजगी. फोटोची गरज नाही.',
    hi: 'हमेशा निजी। फ़ोटो ज़रूरी नहीं।',
  ),
  'Neighbours see your words and photo, and vote. Only officers see the location.': (
    mr: 'शेजारी मजकूर व फोटो पाहून मत देऊ शकतात. स्थान फक्त अधिकाऱ्यांना दिसते.',
    hi: 'पड़ोसी शिकायत और फ़ोटो देखकर वोट दे सकते हैं। लोकेशन केवल अधिकारियों को दिखती है।',
  ),
  'Photo from the spot': (mr: 'घटनास्थळाचा फोटो', hi: 'मौके की फ़ोटो'),
  'Take a photo': (mr: 'फोटो घ्या', hi: 'फ़ोटो लें'),
  'Stand at the problem. The app also saves the location.': (
    mr: 'घटनास्थळी उभे रहा. ॲप स्थानही जतन करते.',
    hi: 'मौके पर खड़े हों। ऐप लोकेशन भी सहेजता है।',
  ),
  'Your photo': (mr: 'तुमचा फोटो', hi: 'आपकी फ़ोटो'),
  'Location saved': (mr: 'स्थान जतन केले', hi: 'लोकेशन सहेजी गई'),
  'This stays confidential': (mr: 'हे गोपनीय राहील', hi: 'यह गोपनीय रहेगा'),
  'An authorised officer reviews it. Your identity is hidden, and it is never closed automatically.':
      (
        mr: 'अधिकृत अधिकारी तपासणी करतात. तुमची ओळख गोपनीय राहते. तक्रार आपोआप बंद होत नाही.',
        hi: 'अधिकृत अधिकारी समीक्षा करते हैं। आपकी पहचान गुप्त रहती है और शिकायत अपने आप बंद नहीं होती।',
      ),
  'In danger now? Call 112': (
    mr: 'धोक्यात आहात? ११२ वर कॉल करा',
    hi: 'खतरे में हैं? ११२ पर कॉल करें',
  ),
  'The list could not be read.': (mr: 'यादी उघडता आली नाही.', hi: 'सूची नहीं खुल सकी।'),
  'Confidential': (mr: 'गोपनीय', hi: 'गोपनीय'),
  'Check before you send': (mr: 'पाठवण्याआधी तपासा', hi: 'भेजने से पहले जाँचें'),
  'Send complaint': (mr: 'तक्रार पाठवा', hi: 'शिकायत भेजें'),
  'Change something': (mr: 'बदल करा', hi: 'बदलाव करें'),
  'Neighbours will see': (mr: 'शेजाऱ्यांना दिसेल', hi: 'पड़ोसियों को दिखेगा'),
  'Only officers will see': (mr: 'फक्त अधिकाऱ्यांना दिसेल', hi: 'केवल अधिकारियों को दिखेगा'),
  'Just now': (mr: 'आत्ताच', hi: 'अभी'),
  'We hid a number or address you typed. ': (
    mr: 'तुम्ही लिहिलेला क्रमांक किंवा पत्ता लपवला आहे. ',
    hi: 'आपका लिखा नंबर या पता छिपा दिया है। ',
  ),
  'Remove any name or address. Take the photo again if it shows a face or number plate.': (
    mr: 'नाव किंवा पत्ता काढा. चेहरा किंवा वाहन क्रमांक दिसत असल्यास पुन्हा फोटो घ्या.',
    hi: 'नाम या पता हटा दें। चेहरा या नंबर प्लेट दिखे तो फिर फ़ोटो लें।',
  ),
  'Hidden from neighbours': (mr: 'शेजाऱ्यांना दिसणार नाही', hi: 'पड़ोसियों से छिपा है'),
  'Location of the photo': (mr: 'फोटोचे ठिकाण', hi: 'फ़ोटो की जगह'),
  'Urgency': (mr: 'तातडी', hi: 'प्राथमिकता'),
  'Reporter': (mr: 'तक्रारदार', hi: 'शिकायतकर्ता'),
  'Your account': (mr: 'तुमचे खाते', hi: 'आपका खाता'),
  'Your complaint is sent': (mr: 'तक्रार पाठवली आहे', hi: 'शिकायत भेज दी गई है'),
  'People in {} can now vote on it.': (
    mr: '{} येथील लोक आता मत देऊ शकतात.',
    hi: '{} के लोग अब वोट दे सकते हैं।',
  ),
  'It is private. Only officers can see it.': (
    mr: 'ही खाजगी आहे. फक्त अधिकाऱ्यांना दिसेल.',
    hi: 'यह निजी है। केवल अधिकारी देख सकते हैं।',
  ),
  'Number': (mr: 'क्रमांक', hi: 'क्रमांक'),
  'No date yet': (mr: 'तारीख ठरलेली नाही', hi: 'अभी तारीख तय नहीं है'),
  'Follow my complaint': (mr: 'तक्रारीची स्थिती पाहा', hi: 'शिकायत की स्थिति देखें'),
  'Back to home': (mr: 'मुख्यपृष्ठावर जा', hi: 'होम पर जाएँ'),
  'Sample complaints': (mr: 'नमुना तक्रारी', hi: 'नमूना शिकायतें'),
  'Sample': (mr: 'नमुना', hi: 'नमूना'),
  'Comments': (mr: 'प्रतिक्रिया', hi: 'टिप्पणियाँ'),
  'Add a comment': (mr: 'प्रतिक्रिया लिहा', hi: 'टिप्पणी लिखें'),
  'Send': (mr: 'पाठवा', hi: 'भेजें'),
  'You': (mr: 'तुम्ही', hi: 'आप'),
  'Neighbour': (mr: 'शेजारी', hi: 'पड़ोसी'),
  'Saved on this device only': (
    mr: 'फक्त या उपकरणावर जतन केले जाते',
    hi: 'सिर्फ़ इस डिवाइस पर सहेजा जाता है',
  ),
  'Could not save. Try again.': (
    mr: 'जतन करता आले नाही. पुन्हा प्रयत्न करा.',
    hi: 'सहेज नहीं सके। फिर कोशिश करें।',
  ),
  'working': (mr: 'काम सुरू आहे', hi: 'काम जारी है'),
  'Stage': (mr: 'टप्पा', hi: 'चरण'),
  'Potholes / damaged roads': (mr: 'खड्डे किंवा खराब रस्ते', hi: 'गड्ढे या क्षतिग्रस्त सड़कें'),
  'Footpath / sidewalk damage': (mr: 'खराब पदपथ', hi: 'क्षतिग्रस्त फुटपाथ'),
  'Pipeline leakage': (mr: 'जलवाहिनीची गळती', hi: 'पाइपलाइन में रिसाव'),
  'Irregular water supply': (mr: 'अनियमित पाणीपुरवठा', hi: 'अनियमित जल आपूर्ति'),
  'Water quality concern': (mr: 'पाण्याच्या गुणवत्तेची समस्या', hi: 'पानी की गुणवत्ता'),
  'Missed waste collection': (mr: 'कचरा उचलला नाही', hi: 'कचरा नहीं उठाया'),
  'Open dumping / litter': (mr: 'उघड्यावर कचरा', hi: 'खुले में कचरा'),
  'Blocked drainage': (mr: 'तुंबलेली गटारे', hi: 'बंद नाली'),
  'Streetlight not working': (mr: 'पथदिवा बंद', hi: 'स्ट्रीट लाइट बंद'),
  'Exposed wire / electrical hazard': (
    mr: 'उघडी तार किंवा विजेचा धोका',
    hi: 'खुला तार या बिजली का खतरा',
  ),
  'Public health centre facility issue': (
    mr: 'आरोग्य केंद्रातील सुविधांची समस्या',
    hi: 'स्वास्थ्य केंद्र की सुविधाओं की समस्या',
  ),
  'Unsafe public sanitation condition': (
    mr: 'सार्वजनिक स्वच्छतेचा धोका',
    hi: 'सार्वजनिक सफ़ाई की समस्या',
  ),
  'Delayed certificate / record service': (
    mr: 'प्रमाणपत्र किंवा नोंद मिळण्यास विलंब',
    hi: 'प्रमाणपत्र या रिकॉर्ड मिलने में देरी',
  ),
  'Land record correction request': (mr: 'जमीन नोंद दुरुस्ती', hi: 'भूमि रिकॉर्ड सुधार'),
  'Gram panchayat service issue': (
    mr: 'ग्रामपंचायत सेवेची समस्या',
    hi: 'ग्राम पंचायत सेवा की समस्या',
  ),
  'Public park / public space maintenance': (
    mr: 'उद्यान आणि सार्वजनिक जागेची देखभाल',
    hi: 'पार्क और सार्वजनिक स्थल का रखरखाव',
  ),
  'Women safety / harassment concern': (
    mr: 'महिला सुरक्षा किंवा छळ',
    hi: 'महिला सुरक्षा या उत्पीड़न',
  ),
  'Child safety / protection concern': (
    mr: 'बाल सुरक्षा आणि संरक्षण',
    hi: 'बाल सुरक्षा और संरक्षण',
  ),
  'Welfare scheme application delay': (
    mr: 'कल्याणकारी योजनेच्या अर्जाला विलंब',
    hi: 'कल्याण योजना के आवेदन में देरी',
  ),
  'Government school infrastructure issue': (
    mr: 'शासकीय शाळेतील सुविधांची समस्या',
    hi: 'सरकारी स्कूल की सुविधाओं की समस्या',
  ),
  'Bus stop / public transport facility issue': (
    mr: 'बस थांबा किंवा सार्वजनिक वाहतूक समस्या',
    hi: 'बस स्टॉप या सार्वजनिक परिवहन की समस्या',
  ),
  'Agricultural extension service request': (
    mr: 'कृषी विस्तार सेवा विनंती',
    hi: 'कृषि विस्तार सेवा अनुरोध',
  ),
  'Irrigation support / canal maintenance': (
    mr: 'सिंचन मदत किंवा कालव्याची देखभाल',
    hi: 'सिंचाई सहायता या नहर का रखरखाव',
  ),
  'Veterinary service access issue': (
    mr: 'पशुवैद्यकीय सेवा मिळण्यात अडचण',
    hi: 'पशु चिकित्सा सेवा की समस्या',
  ),
  'Ration shop service grievance': (mr: 'रेशन दुकानाची तक्रार', hi: 'राशन दुकान की शिकायत'),
  'Threat / immediate public safety concern': (
    mr: 'धमकी किंवा सार्वजनिक सुरक्षेला धोका',
    hi: 'धमकी या सार्वजनिक सुरक्षा को खतरा',
  ),
  'Localised flooding / storm damage': (
    mr: 'पूर किंवा वादळामुळे नुकसान',
    hi: 'जलभराव या तूफ़ान से नुकसान',
  ),
  'Complaint routed to wrong department': (
    mr: 'चुकीच्या विभागाकडे पाठवलेली तक्रार',
    hi: 'गलत विभाग को भेजी गई शिकायत',
  ),
  'Repeated unresolved civic issue': (
    mr: 'वारंवार उद्भवणारी अनिर्णित समस्या',
    hi: 'बार-बार होने वाली अनसुलझी समस्या',
  ),
  'Confidential medical-service access concern': (
    mr: 'वैद्यकीय सेवेची गोपनीय समस्या',
    hi: 'चिकित्सा सेवा की गोपनीय समस्या',
  ),
  'Agriculture': (mr: 'कृषी', hi: 'कृषि'),
  'Animal Husbandry': (mr: 'पशुसंवर्धन', hi: 'पशुपालन'),
  'Disaster Management': (mr: 'आपत्ती व्यवस्थापन', hi: 'आपदा प्रबंधन'),
  'District Coordination': (mr: 'जिल्हा समन्वय', hi: 'ज़िला समन्वय'),
  'Drainage and Flooding': (mr: 'जलनिस्सारण आणि पूर', hi: 'जल निकासी और बाढ़'),
  'Education': (mr: 'शिक्षण', hi: 'शिक्षा'),
  'Food and Civil Supplies': (mr: 'अन्न व नागरी पुरवठा', hi: 'खाद्य और नागरिक आपूर्ति'),
  'Municipal Civic Services': (mr: 'नगरपालिका सेवा', hi: 'नगरपालिका सेवाएँ'),
  'Public Health Services': (mr: 'सार्वजनिक आरोग्य सेवा', hi: 'सार्वजनिक स्वास्थ्य सेवाएँ'),
  'Public Safety': (mr: 'सार्वजनिक सुरक्षा', hi: 'सार्वजनिक सुरक्षा'),
  'Revenue and Land Records': (mr: 'महसूल व भूमी अभिलेख', hi: 'राजस्व और भूमि रिकॉर्ड'),
  'Roads and Infrastructure': (mr: 'रस्ते व पायाभूत सुविधा', hi: 'सड़कें और बुनियादी ढाँचा'),
  'Rural Civic Services': (mr: 'ग्रामीण नागरी सेवा', hi: 'ग्रामीण नागरिक सेवाएँ'),
  'Sanitation and Waste': (mr: 'स्वच्छता व कचरा', hi: 'सफ़ाई और कचरा'),
  'Social Welfare': (mr: 'समाजकल्याण', hi: 'समाज कल्याण'),
  'Street Lighting and Electricity': (mr: 'पथदिवे व वीज', hi: 'सड़क की रोशनी और बिजली'),
  'Transport': (mr: 'वाहतूक', hi: 'परिवहन'),
  'Water Supply': (mr: 'पाणीपुरवठा', hi: 'जल आपूर्ति'),
  'Women and Child Welfare': (mr: 'महिला व बालकल्याण', hi: 'महिला और बाल कल्याण'),
  'Agriculture Department': (mr: 'कृषी विभाग', hi: 'कृषि विभाग'),
  'Animal Husbandry Department': (mr: 'पशुसंवर्धन विभाग', hi: 'पशुपालन विभाग'),
  'Disaster Management Cell': (mr: 'आपत्ती व्यवस्थापन कक्ष', hi: 'आपदा प्रबंधन प्रकोष्ठ'),
  'District Grievance Coordination Cell': (
    mr: 'जिल्हा तक्रार समन्वय कक्ष',
    hi: 'ज़िला शिकायत समन्वय प्रकोष्ठ',
  ),
  'Education Department': (mr: 'शिक्षण विभाग', hi: 'शिक्षा विभाग'),
  'Food and Civil Supplies Department': (
    mr: 'अन्न व नागरी पुरवठा विभाग',
    hi: 'खाद्य एवं नागरिक आपूर्ति विभाग',
  ),
  'Municipal Administration': (mr: 'नगर प्रशासन', hi: 'नगर प्रशासन'),
  'Public Health Department': (mr: 'सार्वजनिक आरोग्य विभाग', hi: 'सार्वजनिक स्वास्थ्य विभाग'),
  'Police / Public Safety Liaison': (
    mr: 'पोलीस व सार्वजनिक सुरक्षा संपर्क',
    hi: 'पुलिस और सार्वजनिक सुरक्षा संपर्क',
  ),
  'Revenue Department': (mr: 'महसूल विभाग', hi: 'राजस्व विभाग'),
  'Public Works Department': (mr: 'सार्वजनिक बांधकाम विभाग', hi: 'लोक निर्माण विभाग'),
  'Rural Development Department': (mr: 'ग्रामविकास विभाग', hi: 'ग्रामीण विकास विभाग'),
  'Sanitation Department': (mr: 'स्वच्छता विभाग', hi: 'सफ़ाई विभाग'),
  'Social Justice Department': (mr: 'सामाजिक न्याय विभाग', hi: 'सामाजिक न्याय विभाग'),
  'Electricity Distribution Department': (mr: 'वीज वितरण विभाग', hi: 'बिजली वितरण विभाग'),
  'Transport Department': (mr: 'वाहतूक विभाग', hi: 'परिवहन विभाग'),
  'Water Supply Department': (mr: 'पाणीपुरवठा विभाग', hi: 'जल आपूर्ति विभाग'),
  'District Child Protection Unit': (mr: 'जिल्हा बाल संरक्षण कक्ष', hi: 'ज़िला बाल संरक्षण इकाई'),
  'District Women Support Cell': (
    mr: 'जिल्हा महिला सहाय्य कक्ष',
    hi: 'ज़िला महिला सहायता प्रकोष्ठ',
  ),
  'A supervisor checks it': (mr: 'पर्यवेक्षक तपासतात', hi: 'पर्यवेक्षक जाँचते हैं'),
  'A supervisor checks it, then the citizen confirms. The case stays open until then.': (
    mr: 'पर्यवेक्षक तपासतात, मग नागरिक खात्री करतात. तोपर्यंत तक्रार उघडी राहते.',
    hi: 'पर्यवेक्षक जाँचते हैं, फिर नागरिक पुष्टि करते हैं। तब तक शिकायत खुली रहती है।',
  ),
  'A supervisor compares it with the photo of the citizen.': (
    mr: 'पर्यवेक्षक तो नागरिकाच्या फोटोशी ताडून पाहतात.',
    hi: 'पर्यवेक्षक इसकी तुलना नागरिक की फ़ोटो से करते हैं।',
  ),
  'Administrator': (mr: 'प्रशासक', hi: 'प्रशासक'),
  'All departments': (mr: 'सर्व विभाग', hi: 'सभी विभाग'),
  'All open': (mr: 'सर्व उघड्या', hi: 'सभी खुली'),
  'Already decided': (mr: 'आधीच निर्णय झाला', hi: 'निर्णय हो चुका है'),
  'Another supervisor was faster, or the work was sent again.': (
    mr: 'दुसऱ्या पर्यवेक्षकाने आधी निर्णय दिला, किंवा काम पुन्हा पाठवले गेले.',
    hi: 'किसी और पर्यवेक्षक ने पहले निर्णय दिया, या काम दोबारा भेजा गया।',
  ),
  'Approve, ask the citizen': (
    mr: 'मंजूर करा, नागरिकाला विचारा',
    hi: 'मंज़ूर करें, नागरिक से पूछें',
  ),
  'Ask the citizen a question': (mr: 'नागरिकाला प्रश्न विचारा', hi: 'नागरिक से सवाल पूछें'),
  'Automatic check, only a hint': (
    mr: 'आपोआप तपासणी, फक्त संकेत',
    hi: 'स्वचालित जाँच, सिर्फ़ एक संकेत',
  ),
  'Back to my work': (mr: 'माझ्या कामाकडे परत', hi: 'मेरे काम पर वापस'),
  'Check the work': (mr: 'काम तपासा', hi: 'काम जाँचें'),
  'Choose another place': (mr: 'दुसरे ठिकाण निवडा', hi: 'दूसरी जगह चुनें'),
  'Choose it below. Only places in Nanded district are listed.': (
    mr: 'खाली निवडा. यादीत फक्त नांदेड जिल्ह्यातील ठिकाणे आहेत.',
    hi: 'नीचे से चुनें। सूची में सिर्फ़ नांदेड़ ज़िले की जगहें हैं।',
  ),
  'Completed': (mr: 'पूर्ण झाले', hi: 'पूरा हुआ'),
  'Confidential. Do not talk about this case with neighbours.': (
    mr: 'गोपनीय. या तक्रारीबद्दल शेजाऱ्यांशी बोलू नका.',
    hi: 'गोपनीय। इस शिकायत के बारे में पड़ोसियों से बात न करें।',
  ),
  'Confirmed by the person who reported it': (
    mr: 'तक्रारदाराने खात्री केली',
    hi: 'शिकायत करने वाले ने पुष्टि की',
  ),
  'Confirmed by the person who reported it. Prototype with sample data.': (
    mr: 'तक्रारदाराने खात्री केली. नमुना माहितीसह प्रारूप.',
    hi: 'शिकायत करने वाले ने पुष्टि की। नमूना डेटा वाला प्रोटोटाइप।',
  ),
  'Could not share. Try again.': (
    mr: 'शेअर करता आले नाही. पुन्हा प्रयत्न करा.',
    hi: 'साझा नहीं हो सका। फिर कोशिश करें।',
  ),
  'Department sign in': (mr: 'विभाग साइन इन', hi: 'विभाग साइन इन'),
  'Directions to the reported place': (
    mr: 'तक्रारीच्या ठिकाणाचा रस्ता',
    hi: 'शिकायत की जगह का रास्ता',
  ),
  'Distance': (mr: 'अंतर', hi: 'दूरी'),
  'Do these first': (mr: 'ही आधी करा', hi: 'पहले ये करें'),
  'Due this week': (mr: 'या आठवड्यात मुदत', hi: 'इस हफ़्ते की समय-सीमा'),
  'Due today': (mr: 'मुदत आज', hi: 'समय-सीमा आज'),
  'Due tomorrow': (mr: 'मुदत उद्या', hi: 'समय-सीमा कल'),
  'Due {}': (mr: 'मुदत {}', hi: 'समय-सीमा {}'),
  'Enter your username and password.': (
    mr: 'वापरकर्तानाव आणि पासवर्ड लिहा.',
    hi: 'यूज़रनेम और पासवर्ड लिखें।',
  ),
  'Finding your village…': (mr: 'तुमचे गाव शोधत आहे…', hi: 'आपका गाँव खोज रहे हैं…'),
  'Fixed in {}': (mr: '{} दुरुस्त', hi: '{} में ठीक हुआ'),
  'Fixed near you': (mr: 'तुमच्या जवळ दुरुस्त', hi: 'आपके पास ठीक हुआ'),
  'Fixed this month': (mr: 'या महिन्यात दुरुस्त', hi: 'इस महीने ठीक हुईं'),
  "For officers and supervisors. You see only your own department's cases.": (
    mr: 'अधिकारी आणि पर्यवेक्षकांसाठी. तुम्हाला फक्त तुमच्या विभागाच्या तक्रारी दिसतात.',
    hi: 'अधिकारियों और पर्यवेक्षकों के लिए। आपको सिर्फ़ अपने विभाग की शिकायतें दिखती हैं।',
  ),
  'Go and look first. Your answer helps the officer.': (
    mr: 'आधी जाऊन पहा. तुमच्या उत्तराची अधिकाऱ्यांना मदत होते.',
    hi: 'पहले जाकर देखें। आपके जवाब से अधिकारी को मदद मिलती है।',
  ),
  'Go within {} m of the reported photo. The camera opens there.': (
    mr: 'तक्रारीच्या फोटोपासून {} मीटरच्या आत जा. तिथे कॅमेरा उघडतो.',
    hi: 'शिकायत की फ़ोटो से {} मीटर के अंदर जाएँ। कैमरा वहाँ खुलेगा।',
  ),
  'Handle complaints of my department': (
    mr: 'माझ्या विभागाच्या तक्रारी हाताळा',
    hi: 'अपने विभाग की शिकायतें संभालें',
  ),
  'I am a citizen': (mr: 'मी नागरिक आहे', hi: 'मैं नागरिक हूँ'),
  'I am an officer': (mr: 'मी अधिकारी आहे', hi: 'मैं अधिकारी हूँ'),
  'Is it really fixed?': (mr: 'खरंच दुरुस्त झाले का?', hi: 'क्या सच में ठीक हुआ?'),
  'Is the finished work clear?': (
    mr: 'पूर्ण झालेले काम स्पष्ट दिसते का?',
    hi: 'क्या पूरा हुआ काम साफ़ दिख रहा है?',
  ),
  'Neighbours may see the completed photo': (
    mr: 'शेजारी पूर्ण कामाचा फोटो पाहू शकतात',
    hi: 'पड़ोसी पूरे काम की फ़ोटो देख सकते हैं',
  ),
  'It shows no faces, number plates or documents.': (
    mr: 'त्यात चेहरे, वाहन क्रमांक किंवा कागदपत्रे दिसत नाहीत.',
    hi: 'इसमें चेहरे, गाड़ी के नंबर या दस्तावेज़ नहीं दिखते।',
  ),
  'Look at both photos yourself.': (mr: 'दोन्ही फोटो स्वतः पहा.', hi: 'दोनों फ़ोटो ख़ुद देखें।'),
  'Most supported': (mr: 'सर्वाधिक समर्थन', hi: 'सबसे ज़्यादा समर्थन'),
  'My work': (mr: 'माझे काम', hi: 'मेरा काम'),
  'Neighbours': (mr: 'शेजारी', hi: 'पड़ोसी'),
  'Neighbours see the photo if you share the complaint, with the village and date only. Officers also see the exact place.':
      (
        mr: 'तक्रार शेअर केल्यास शेजाऱ्यांना फोटो दिसतो, त्यावर फक्त गाव आणि तारीख असते. अधिकाऱ्यांना नेमके ठिकाणही दिसते.',
        hi: 'शिकायत साझा करने पर पड़ोसियों को फ़ोटो दिखती है, उस पर सिर्फ़ गाँव और तारीख़ होती है। अधिकारियों को सही जगह भी दिखती है।',
      ),
  'No open cases. Well done.': (
    mr: 'उघड्या तक्रारी नाहीत. छान काम.',
    hi: 'कोई खुली शिकायत नहीं। बहुत बढ़िया।',
  ),
  'No photo': (mr: 'फोटो नाही', hi: 'फ़ोटो नहीं'),
  'No place to compare': (mr: 'तुलनेसाठी ठिकाण नाही', hi: 'तुलना के लिए जगह नहीं'),
  'Not fixed': (mr: 'दुरुस्त नाही', hi: 'ठीक नहीं हुआ'),
  'Not the same person who did the work': (
    mr: 'काम करणारी व्यक्ती नाही',
    hi: 'काम करने वाला व्यक्ति नहीं',
  ),
  'Nothing is confirmed as fixed yet.': (
    mr: 'अजून काहीही दुरुस्त झाल्याची खात्री नाही.',
    hi: 'अभी तक कुछ भी ठीक होने की पुष्टि नहीं हुई।',
  ),
  'Nothing is waiting here now.': (
    mr: 'इथे आता काहीही बाकी नाही.',
    hi: 'यहाँ अभी कुछ बाकी नहीं है।',
  ),
  'Nothing waits for your check.': (
    mr: 'तुमच्या तपासणीसाठी काहीही बाकी नाही.',
    hi: 'आपकी जाँच के लिए कुछ बाकी नहीं है।',
  ),
  'Officer': (mr: 'अधिकारी', hi: 'अधिकारी'),
  'Officer note': (mr: 'अधिकाऱ्यांची नोंद', hi: 'अधिकारी की टिप्पणी'),
  'Only then is the case resolved': (
    mr: 'त्यानंतरच तक्रार निकाली निघते',
    hi: 'उसके बाद ही शिकायत का समाधान होता है',
  ),
  'Open directions': (mr: 'रस्ता दाखवा', hi: 'रास्ता दिखाएँ'),
  'Overdue': (mr: 'मुदत संपली', hi: 'समय-सीमा पार'),
  'Overdue by {}': (mr: 'मुदत संपून {}', hi: 'समय-सीमा पार हुए {}'),
  'Photo of the finished work': (mr: 'पूर्ण झालेल्या कामाचा फोटो', hi: 'पूरे हुए काम की फ़ोटो'),
  'Place not stored': (mr: 'ठिकाण नोंदवलेले नाही', hi: 'जगह दर्ज नहीं है'),
  'Question sent.': (mr: 'प्रश्न पाठवला.', hi: 'सवाल भेज दिया गया।'),
  'Report problems and vote': (mr: 'समस्या कळवा आणि मत द्या', hi: 'समस्याएँ बताएँ और वोट दें'),
  'Reported photo': (mr: 'तक्रारीचा फोटो', hi: 'शिकायत की फ़ोटो'),
  'Role': (mr: 'भूमिका', hi: 'भूमिका'),
  'See all': (mr: 'सर्व पहा', hi: 'सब देखें'),
  'Send back to the officer': (mr: 'अधिकाऱ्यांकडे परत पाठवा', hi: 'अधिकारी को वापस भेजें'),
  'Send question': (mr: 'प्रश्न पाठवा', hi: 'सवाल भेजें'),
  'Sent back to the officer.': (mr: 'अधिकाऱ्यांकडे परत पाठवले.', hi: 'अधिकारी को वापस भेजा गया।'),
  'Sent for checking': (mr: 'तपासणीसाठी पाठवले', hi: 'जाँच के लिए भेजा गया'),
  'Share': (mr: 'शेअर करा', hi: 'साझा करें'),
  'Staff ID': (mr: 'कर्मचारी आयडी', hi: 'कर्मचारी आईडी'),
  'Choose your own password': (mr: 'तुमचा स्वतःचा पासवर्ड निवडा', hi: 'अपना पासवर्ड चुनें'),
  'You signed in with a temporary password. Only you should know the new one.': (
    mr: 'तुम्ही तात्पुरत्या पासवर्डने साइन इन केले आहे. नवीन पासवर्ड फक्त तुम्हालाच माहीत असावा.',
    hi: 'आपने अस्थायी पासवर्ड से साइन इन किया है। नया पासवर्ड सिर्फ़ आपको पता होना चाहिए।',
  ),
  'New password': (mr: 'नवीन पासवर्ड', hi: 'नया पासवर्ड'),
  'New password again': (mr: 'नवीन पासवर्ड पुन्हा', hi: 'नया पासवर्ड फिर से'),
  'Save and sign in': (mr: 'जतन करा आणि साइन इन करा', hi: 'सहेजें और साइन इन करें'),
  'The two passwords are not the same.': (
    mr: 'दोन्ही पासवर्ड सारखे नाहीत.',
    hi: 'दोनों पासवर्ड एक जैसे नहीं हैं।',
  ),
  'Choose a password that differs from the one you were given.': (
    mr: 'दिलेल्या पासवर्डपेक्षा वेगळा पासवर्ड निवडा.',
    hi: 'दिए गए पासवर्ड से अलग पासवर्ड चुनें।',
  ),
  'Staff username': (mr: 'कर्मचारी वापरकर्तानाव', hi: 'कर्मचारी यूज़रनेम'),
  'Stand where the reported photo was taken. No gallery photos.': (
    mr: 'तक्रारीचा फोटो जिथे काढला तिथे उभे रहा. गॅलरीतील फोटो चालत नाहीत.',
    hi: 'वहीं खड़े हों जहाँ शिकायत की फ़ोटो ली गई थी। गैलरी की फ़ोटो नहीं चलेगी।',
  ),
  'Start work': (mr: 'काम सुरू करा', hi: 'काम शुरू करें'),
  'Still waiting': (mr: 'अजून बाकी', hi: 'अभी बाकी'),
  'Submit as completed': (mr: 'पूर्ण झाले म्हणून पाठवा', hi: 'पूरा हुआ बताकर भेजें'),
  'Supervisor': (mr: 'पर्यवेक्षक', hi: 'पर्यवेक्षक'),
  'Taken {} from the reported photo': (
    mr: 'तक्रारीच्या फोटोपासून {} वर काढला',
    hi: 'शिकायत की फ़ोटो से {} पर ली गई',
  ),
  'TakrarSetu for staff': (mr: 'कर्मचाऱ्यांसाठी तक्रारसेतू', hi: 'कर्मचारियों के लिए तक्रारसेतु'),
  'The citizen confirms the fix': (
    mr: 'नागरिक दुरुस्तीची खात्री करतात',
    hi: 'नागरिक मरम्मत की पुष्टि करते हैं',
  ),
  'The citizen is asked now.': (mr: 'आता नागरिकाला विचारले आहे.', hi: 'अब नागरिक से पूछा गया है।'),
  'The citizen reads this. Do not write names.': (
    mr: 'हे नागरिक वाचतात. नावे लिहू नका.',
    hi: 'इसे नागरिक पढ़ते हैं। नाम न लिखें।',
  ),
  'The photo shows another place.': (
    mr: 'फोटो दुसऱ्या ठिकाणाचा आहे.',
    hi: 'फ़ोटो किसी और जगह की है।',
  ),
  'The supervisor sent it back': (mr: 'पर्यवेक्षकांनी परत पाठवले', hi: 'पर्यवेक्षक ने वापस भेजा'),
  'The username or password is wrong.': (
    mr: 'वापरकर्तानाव किंवा पासवर्ड चुकीचा आहे.',
    hi: 'यूज़रनेम या पासवर्ड ग़लत है।',
  ),
  'This complaint has no photo with a place. The supervisor cannot compare the position.': (
    mr: 'या तक्रारीत ठिकाणासह फोटो नाही. पर्यवेक्षक ठिकाणाची तुलना करू शकत नाहीत.',
    hi: 'इस शिकायत में जगह वाली फ़ोटो नहीं है। पर्यवेक्षक जगह की तुलना नहीं कर सकते।',
  ),
  'This is a hint for the officer. Only the person who reported it can confirm the fix.': (
    mr: 'हा अधिकाऱ्यांसाठी संकेत आहे. दुरुस्तीची खात्री फक्त तक्रारदार करू शकतात.',
    hi: 'यह अधिकारी के लिए एक संकेत है। मरम्मत की पुष्टि सिर्फ़ शिकायत करने वाला कर सकता है।',
  ),
  'This week': (mr: 'या आठवड्यात', hi: 'इस हफ़्ते'),
  'To check': (mr: 'तपासायचे', hi: 'जाँचना है'),
  'Usual time to fix': (mr: 'दुरुस्तीचा नेहमीचा वेळ', hi: 'ठीक होने का आम समय'),
  'Usual time: not enough data': (
    mr: 'नेहमीचा वेळ: पुरेशी माहिती नाही',
    hi: 'आम समय: पर्याप्त जानकारी नहीं',
  ),
  'We could not find your village': (mr: 'तुमचे गाव सापडले नाही', hi: 'आपका गाँव नहीं मिला'),
  'What did you check?': (mr: 'तुम्ही काय तपासले?', hi: 'आपने क्या जाँचा?'),
  'What must be changed?': (mr: 'काय बदलायला हवे?', hi: 'क्या बदलना चाहिए?'),
  'What was done?': (mr: 'काय काम केले?', hi: 'क्या काम किया गया?'),
  'Work': (mr: 'काम', hi: 'काम'),
  'Work is finished: take photo': (mr: 'काम पूर्ण: फोटो घ्या', hi: 'काम पूरा: फ़ोटो लें'),
  'Yes, fixed': (mr: 'होय, दुरुस्त', hi: 'हाँ, ठीक हुआ'),
  'You and {} neighbours supported this': (
    mr: 'तुम्ही आणि {} शेजाऱ्यांनी समर्थन दिले',
    hi: 'आपने और {} पड़ोसियों ने समर्थन दिया',
  ),
  'You are at the place': (mr: 'तुम्ही ठिकाणी आहात', hi: 'आप सही जगह पर हैं'),
  'You are too far away': (mr: 'तुम्ही खूप दूर आहात', hi: 'आप बहुत दूर हैं'),
  'You decide. Their answers are only a hint.': (
    mr: 'निर्णय तुमचा. त्यांची उत्तरे फक्त संकेत आहेत.',
    hi: 'फ़ैसला आपका है। उनके जवाब सिर्फ़ संकेत हैं।',
  ),
  'You seem to be in': (mr: 'तुम्ही इथे आहात असे दिसते', hi: 'लगता है आप यहाँ हैं'),
  'You sent this work, so another supervisor must check it.': (
    mr: 'हे काम तुम्ही पाठवले, म्हणून दुसऱ्या पर्यवेक्षकांनी तपासले पाहिजे.',
    hi: 'यह काम आपने भेजा है, इसलिए किसी और पर्यवेक्षक को जाँचना होगा।',
  ),
  'You submitted the photo': (mr: 'तुम्ही फोटो पाठवला', hi: 'आपने फ़ोटो भेजी'),
  'You supported this': (mr: 'तुम्ही समर्थन दिले', hi: 'आपने समर्थन दिया'),
  'Your phone looked up the name. We do not save your position.': (
    mr: 'नाव तुमच्या फोनने शोधले. आम्ही तुमचे स्थान जतन करत नाही.',
    hi: 'नाम आपके फ़ोन ने खोजा। हम आपकी लोकेशन सहेजते नहीं हैं।',
  ),
  '{} apart, limit 100 m': (mr: '{} अंतर, मर्यादा 100 मी', hi: '{} की दूरी, सीमा 100 मी'),
  '{} days': (mr: '{} दिवस', hi: '{} दिन'),
  '{} fixed': (mr: '{} दुरुस्त', hi: '{} ठीक हुईं'),
  '{} from the reported photo': (mr: 'तक्रारीच्या फोटोपासून {}', hi: 'शिकायत की फ़ोटो से {}'),
  '{} neighbours supported this': (
    mr: '{} शेजाऱ्यांनी समर्थन दिले',
    hi: '{} पड़ोसियों ने समर्थन दिया',
  ),
  '{} new': (mr: '{} नवीन', hi: '{} नई'),
  '{} say fixed': (mr: '{} म्हणतात दुरुस्त', hi: '{} कहते हैं ठीक हुआ'),
  '{} say not fixed': (mr: '{} म्हणतात दुरुस्त नाही', hi: '{} कहते हैं ठीक नहीं हुआ'),
  '{} still waiting': (mr: '{} अजून बाकी', hi: '{} अभी बाकी'),
};
