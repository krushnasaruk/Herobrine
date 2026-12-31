import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../language.dart';
import '../state.dart';
import '../style.dart';

/// Accounts on the developer's own server. Release builds leave these out.
const _testPassword = 'synthetic-demo-1';
const _testCitizens = [
  ('demo1', '9000000001', 'Citizen 1', 'Bhokar Town, has sent complaints'),
  ('demo2', '9000000002', 'Citizen 2', 'Bhokar Town, a neighbour who can vote'),
  ('demo3', '9000000003', 'Citizen 3', 'Another village'),
];

/// The first page: who are you? The language can be changed here too.
class WelcomeScreen extends StatelessWidget {
  const WelcomeScreen({super.key});

  @override
  Widget build(BuildContext context) => AnnotatedRegion(
    value: SystemUiOverlayStyle.light,
    child: Scaffold(
      backgroundColor: ink,
      body: Stack(
        children: [
          const Positioned.fill(
            bottom: 180,
            child: Image(
              image: AssetImage('assets/photos/welcome.jpg'),
              fit: BoxFit.cover,
              excludeFromSemantics: true,
            ),
          ),
          const Positioned.fill(
            bottom: 180,
            child: DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  stops: [0, 0.35, 0.5, 1],
                  colors: [Color(0xd917191d), Color(0x5917191d), Color(0x0017191d), ink],
                ),
              ),
            ),
          ),
          SafeArea(
            child: CustomScrollView(
              slivers: [
                SliverFillRemaining(
                  hasScrollBody: false,
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(24, 24, 24, 16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          spacing: 12,
                          children: [
                            const LogoMark(people: Colors.white),
                            Expanded(
                              child: Align(
                                alignment: Alignment.centerLeft,
                                child: OneLine(
                                  'TakrarSetu',
                                  style: t20.copyWith(color: Colors.white, fontSize: 24),
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 16),
                        const _Languages(),
                        const Spacer(),
                        const SizedBox(height: 48),
                        Text(
                          context.t('See what your village needs fixed'),
                          style: t32.copyWith(color: Colors.white, fontSize: 34),
                        ),
                        const SizedBox(height: 12),
                        Text(
                          context.t(
                            'Report a problem in Marathi, Hindi or English. Neighbours vote on what matters most.',
                          ),
                          style: t16.copyWith(color: Colors.white),
                        ),
                        const SizedBox(height: 32),
                        _role(
                          context,
                          Glyph.user,
                          'I am a citizen',
                          'Report problems and vote',
                          const SignInScreen(isNew: false),
                        ),
                        const SizedBox(height: 12),
                        _role(
                          context,
                          Glyph.mine,
                          'I am an officer',
                          'Handle complaints of my department',
                          const StaffSignInScreen(),
                        ),
                        if (kDebugMode)
                          TextButton(
                            style: TextButton.styleFrom(foregroundColor: Colors.white),
                            onPressed: () => _developerSignIn(context),
                            child: Text(context.t('Developer sign-in')),
                          ),
                        const SizedBox(height: 12),
                        Text(
                          context.t('Prototype with sample data. Not a government service.'),
                          textAlign: TextAlign.center,
                          style: t14.copyWith(color: Colors.white),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );

  Future<void> _developerSignIn(BuildContext context) async {
    final chosen = await showModalBottomSheet<(String, String)>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 24),
                child: Text(context.t('Sign in as a test citizen'), style: t20),
              ),
              for (final (username, phone, name, note) in _testCitizens)
                ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: 24),
                  title: Text(context.t(name), style: t16b),
                  subtitle: Text(context.t(note), style: t14),
                  onTap: () => Navigator.pop(context, (username, phone)),
                ),
            ],
          ),
        ),
      ),
    );
    if (chosen == null || !context.mounted) return;
    try {
      // This also signs in to an account that exists.
      await AppScope.of(context).session.register(chosen.$1, _testPassword, chosen.$2);
    } on ApiException catch (e) {
      if (context.mounted) showMessage(context, e.message);
    }
  }

  Widget _role(BuildContext context, Glyph glyph, String title, String note, Widget next) =>
      FilledButton(
        style: FilledButton.styleFrom(
          backgroundColor: Colors.white,
          foregroundColor: ink,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        ),
        onPressed: () => Navigator.push(context, MaterialPageRoute<void>(builder: (_) => next)),
        child: Row(
          spacing: 16,
          children: [
            AppIcon(glyph, color: brand, size: 28),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(context.t(title), style: t20),
                  Text(context.t(note), style: t14.copyWith(fontWeight: FontWeight.normal)),
                ],
              ),
            ),
            const AppIcon(Glyph.next, color: iron, size: 20),
          ],
        ),
      );
}

class _Languages extends StatelessWidget {
  const _Languages();

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    children: [
      for (final MapEntry(key: code, value: name) in languages.entries)
        Semantics(
          selected: context.language == code,
          child: OutlinedButton(
            style: OutlinedButton.styleFrom(
              minimumSize: const Size(0, 48),
              padding: const EdgeInsets.symmetric(horizontal: 14),
              foregroundColor: context.language == code ? ink : Colors.white,
              backgroundColor: context.language == code ? Colors.white : const Color(0x6617191d),
              side: const BorderSide(color: Colors.white),
            ),
            onPressed: () async {
              try {
                await AppScope.of(context).language.select(code);
              } on PlatformException {
                if (context.mounted) showMessage(context, 'Could not save. Try again.');
              }
            },
            child: Text(name),
          ),
        ),
    ],
  );
}

/// Sign in for officers and supervisors. The website uses the same accounts.
class StaffSignInScreen extends StatefulWidget {
  const StaffSignInScreen({super.key});

  @override
  State<StaffSignInScreen> createState() => _StaffSignInScreenState();
}

class _StaffSignInScreenState extends State<StaffSignInScreen> {
  final _name = TextEditingController(), _password = TextEditingController();
  final _own = TextEditingController(), _repeated = TextEditingController();

  /// The server asked for an own password, because the one that was typed is temporary.
  bool _choosing = false;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _password.dispose();
    _own.dispose();
    _repeated.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final name = _name.text.trim();
    if (name.length < 2 || _password.text.isEmpty) {
      setState(() => _error = context.t('Enter your username and password.'));
      return;
    }
    if (_choosing && (_own.text.length < 8 || _own.text != _repeated.text)) {
      setState(
        () => _error = context.t(
          _own.text.length < 8 ? 'At least 8 characters' : 'The two passwords are not the same.',
        ),
      );
      return;
    }
    if (_choosing && _own.text == _password.text) {
      setState(
        () => _error = context.t('Choose a password that differs from the one you were given.'),
      );
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AppScope.of(context).session
          .signInStaff(name, _password.text, newPassword: _choosing ? _own.text : null);
      TextInput.finishAutofillContext();
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.code == 'password_change_required') {
        setState(() => _choosing = true);
        return;
      }
      setState(
        () => _error = context.t(switch (e.code) {
          'invalid_credentials' => 'The username or password is wrong.',
          _ => e.message,
        }),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: ink,
    appBar: AppBar(
      backgroundColor: ink,
      systemOverlayStyle: SystemUiOverlayStyle.light,
      leading: const BackIcon(color: Colors.white),
      title: Text(context.t('TakrarSetu for staff'), style: t20.copyWith(color: Colors.white)),
    ),
    body: DecoratedBox(
      decoration: const BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      child: AutofillGroup(
        child: FormPage(
          actions: [
            if (_error case final error?)
              Semantics(
                liveRegion: true,
                child: Text(error, style: t16.copyWith(color: danger)),
              ),
            BusyButton(
              context.t(_choosing ? 'Save and sign in' : 'Sign in'),
              busy: _busy,
              onPressed: _submit,
            ),
          ],
          children: _choosing
              ? _ownPassword()
              : [
                  const SizedBox(height: 4),
                  Text(context.t('Department sign in'), style: t32),
                  Text(
                    context.t(
                      "For officers and supervisors. You see only your own department's cases.",
                    ),
                    style: t16.copyWith(color: iron),
                  ),
                  Labelled(
                    context.t('Staff username'),
                    child: TextField(
                      controller: _name,
                      autocorrect: false,
                      autofillHints: const [AutofillHints.username],
                      textInputAction: TextInputAction.next,
                      maxLength: 64,
                      decoration: const InputDecoration(counterText: ''),
                    ),
                  ),
                  Labelled(
                    context.t('Password'),
                    child: TextField(
                      controller: _password,
                      obscureText: true,
                      autocorrect: false,
                      enableSuggestions: false,
                      autofillHints: const [AutofillHints.password],
                      onSubmitted: (_) => _busy ? null : _submit(),
                      maxLength: 256,
                      decoration: const InputDecoration(counterText: ''),
                    ),
                  ),
                ],
        ),
      ),
    ),
  );

  List<Widget> _ownPassword() => [
    const SizedBox(height: 4),
    Text(context.t('Choose your own password'), style: t32),
    Text(
      context.t('You signed in with a temporary password. Only you should know the new one.'),
      style: t16.copyWith(color: iron),
    ),
    for (final (label, field) in [('New password', _own), ('New password again', _repeated)])
      Labelled(
        context.t(label),
        child: TextField(
          key: ValueKey(label),
          controller: field,
          obscureText: true,
          autocorrect: false,
          enableSuggestions: false,
          autofillHints: const [AutofillHints.newPassword],
          maxLength: 128,
          decoration: InputDecoration(
            counterText: '',
            helperText: field == _own ? context.t('At least 8 characters') : null,
          ),
        ),
      ),
  ];
}

/// Sign in, or create an account.
class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key, required this.isNew});

  final bool isNew;

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  final _name = TextEditingController(), _password = TextEditingController();
  final _phone = TextEditingController();
  bool _hidden = true, _busy = false;
  String? _nameError, _phoneError, _passwordError;

  @override
  void dispose() {
    _name.dispose();
    _password.dispose();
    _phone.dispose();
    super.dispose();
  }

  Future<void> _sendLink() async {
    final name = _name.text.trim();
    if (!name.contains('@')) {
      return showMessage(
        context,
        'A username has no email address to send a link to. Ask the TakrarSetu team for help.',
      );
    }
    setState(() => _busy = true);
    try {
      await AppScope.of(context).session.api.sendResetLink(name);
      if (mounted) {
        showMessage(
          context,
          'If this address has an account, we sent it a link to choose a new password.',
        );
      }
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Firebase refuses a name that ends with a dot or has two in a row.
  bool _isUsername(String name) =>
      name.length >= 3 &&
      name.length <= 32 &&
      RegExp(r'^[a-z][a-z0-9]*([._][a-z0-9]+)*$').hasMatch(name.toLowerCase());

  Future<void> _submit() async {
    final name = _name.text.trim(), phone = _phone.text.replaceAll(RegExp(r'[\s-]'), '');
    setState(() {
      _nameError = name.isEmpty
          ? context.t('Enter your username.')
          : widget.isNew && !_isUsername(name)
          ? context.t('Use 3 to 32 English letters or digits, starting with a letter.')
          : null;
      _phoneError = widget.isNew && !RegExp(r'^[6-9]\d{9}$').hasMatch(phone)
          ? context.t('Enter your 10-digit mobile number.')
          : null;
      _passwordError = switch (_password.text.length) {
        0 => context.t('Enter your password.'),
        < 8 when widget.isNew => context.t('Use at least 8 characters.'),
        _ => null,
      };
    });
    if ((_nameError ?? _phoneError ?? _passwordError) != null) return;
    setState(() => _busy = true);
    final session = AppScope.of(context).session;
    try {
      await (widget.isNew
          ? session.register(name, _password.text, phone)
          : session.signIn(name, _password.text));
      TextInput.finishAutofillContext();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        if (e.code == 'username_taken') {
          _nameError = context.t(e.message);
        } else if (e.code == 'invalid_credentials') {
          _passwordError = context.t(e.message);
        } else {
          showMessage(context, e.message);
        }
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final isNew = widget.isNew;
    return Scaffold(
      extendBodyBehindAppBar: true,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        systemOverlayStyle: SystemUiOverlayStyle.light,
        leading: const BackIcon(color: Colors.white),
      ),
      body: SafeArea(
        top: false,
        child: AutofillGroup(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: ListView(
                  padding: EdgeInsets.zero,
                  children: [
                    SizedBox(
                      height: 210,
                      child: Stack(
                        fit: StackFit.expand,
                        children: [
                          Image(
                            image: AssetImage('assets/photos/${isNew ? 'pump' : 'tank'}.jpg'),
                            fit: BoxFit.cover,
                            excludeFromSemantics: true,
                          ),
                          const Fade(top: true),
                        ],
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 24,
                        children: [
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            spacing: 8,
                            children: [
                              Text(
                                isNew
                                    ? context.t('Create your account')
                                    : context.t('Welcome back'),
                                style: t32,
                              ),
                              Text(
                                isNew
                                    ? context.t('Neighbours never see your username or number.')
                                    : context.t('Sign in to vote and follow your complaints.'),
                                style: t16.copyWith(color: iron),
                              ),
                            ],
                          ),
                          Labelled(
                            context.t('Username'),
                            child: TextField(
                              controller: _name,
                              autocorrect: false,
                              autofillHints: [
                                isNew ? AutofillHints.newUsername : AutofillHints.username,
                              ],
                              textInputAction: TextInputAction.next,
                              maxLength: 254,
                              decoration: InputDecoration(
                                counterText: '',
                                errorText: _nameError,
                                errorMaxLines: 3,
                              ),
                            ),
                          ),
                          if (isNew)
                            Labelled(
                              context.t('Mobile number'),
                              child: TextField(
                                controller: _phone,
                                keyboardType: TextInputType.phone,
                                autofillHints: const [AutofillHints.telephoneNumberNational],
                                textInputAction: TextInputAction.next,
                                maxLength: 12,
                                decoration: InputDecoration(
                                  prefixText: '+91  ',
                                  // Without this the prefix shows only while typing.
                                  floatingLabelBehavior: FloatingLabelBehavior.always,
                                  counterText: '',
                                  helperText: context.t(
                                    'Complaints you make by phone call from this number appear in the app.',
                                  ),
                                  helperMaxLines: 4,
                                  errorText: _phoneError,
                                ),
                              ),
                            ),
                          Labelled(
                            context.t('Password'),
                            child: TextField(
                              controller: _password,
                              obscureText: _hidden,
                              autocorrect: false,
                              enableSuggestions: false,
                              autofillHints: [
                                isNew ? AutofillHints.newPassword : AutofillHints.password,
                              ],
                              onSubmitted: (_) => _busy ? null : _submit(),
                              maxLength: 128,
                              decoration: InputDecoration(
                                counterText: '',
                                helperText: isNew ? context.t('At least 8 characters') : null,
                                errorText: _passwordError,
                                suffixIcon: IconButton(
                                  tooltip: _hidden
                                      ? context.t('Show password')
                                      : context.t('Hide password'),
                                  onPressed: () => setState(() => _hidden = !_hidden),
                                  icon: AppIcon(_hidden ? Glyph.eye : Glyph.hide, color: iron),
                                ),
                              ),
                            ),
                          ),
                          if (!isNew)
                            Align(
                              alignment: Alignment.centerLeft,
                              child: TextButton(
                                style: TextButton.styleFrom(padding: EdgeInsets.zero),
                                onPressed: _busy ? null : _sendLink,
                                child: Text(context.t('Forgot your password?')),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(24, 8, 24, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 8,
                  children: [
                    BusyButton(
                      isNew ? context.t('Create account') : context.t('Sign in'),
                      busy: _busy,
                      onPressed: _submit,
                    ),
                    OutlinedButton(
                      onPressed: () => Navigator.pushReplacement(
                        context,
                        MaterialPageRoute<void>(builder: (_) => SignInScreen(isNew: !isNew)),
                      ),
                      child: Text(
                        isNew
                            ? context.t('I already have an account')
                            : context.t('Create an account'),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
