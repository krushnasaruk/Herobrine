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
  ('9000000001', 'Citizen 1', 'Bhokar Town, has sent complaints'),
  ('9000000002', 'Citizen 2', 'Bhokar Town, a neighbour who can vote'),
  ('9000000003', 'Citizen 3', 'Another village'),
];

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
                  colors: [Color(0xd91c3049), Color(0x591c3049), Color(0x001c3049), ink],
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
                            Flexible(
                              child: OneLine(
                                'TakrarSetu',
                                style: t32.copyWith(color: Colors.white),
                              ),
                            ),
                          ],
                        ),
                        const Spacer(),
                        const SizedBox(height: 48),
                        Text(
                          context.t('See what your village needs fixed'),
                          style: t32.copyWith(color: Colors.white),
                        ),
                        const SizedBox(height: 12),
                        Text(
                          context.t(
                            'Report a problem in Marathi, Hindi or English. Neighbours vote on what matters most.',
                          ),
                          style: t16.copyWith(color: Colors.white),
                        ),
                        const SizedBox(height: 32),
                        FilledButton(
                          style: FilledButton.styleFrom(
                            backgroundColor: Colors.white,
                            foregroundColor: ink,
                          ),
                          onPressed: () => _open(context, isNew: true),
                          child: Text(context.t('Create account')),
                        ),
                        const SizedBox(height: 12),
                        OutlinedButton(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: Colors.white,
                            side: const BorderSide(color: Colors.white, width: 1.5),
                          ),
                          onPressed: () => _open(context, isNew: false),
                          child: Text(context.t('Sign in')),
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
    final phone = await showModalBottomSheet<String>(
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
              for (final (phone, name, note) in _testCitizens)
                ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: 24),
                  title: Text(context.t(name), style: t16b),
                  subtitle: Text(context.t(note), style: t14),
                  onTap: () => Navigator.pop(context, phone),
                ),
            ],
          ),
        ),
      ),
    );
    if (phone == null || !context.mounted) return;
    final session = AppScope.of(context).session;
    try {
      try {
        await session.signIn(phone, _testPassword);
      } on ApiException catch (e) {
        // A new database does not have the test account yet.
        if (e.code != 'invalid_credentials') rethrow;
        await session.register(phone, _testPassword);
      }
    } on ApiException catch (e) {
      if (context.mounted) showMessage(context, e.message);
    }
  }

  void _open(BuildContext context, {required bool isNew}) =>
      Navigator.push(context, MaterialPageRoute<void>(builder: (_) => SignInScreen(isNew: isNew)));
}

/// Sign in, or create an account.
class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key, required this.isNew});

  final bool isNew;

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  final _phone = TextEditingController(), _password = TextEditingController();
  bool _hidden = true, _busy = false;
  String? _phoneError, _passwordError;

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final phone = _phone.text.replaceAll(RegExp(r'[\s-]'), '');
    setState(() {
      _phoneError = RegExp(r'^[6-9]\d{9}$').hasMatch(phone)
          ? null
          : context.t('Enter your 10-digit mobile number.');
      _passwordError = switch (_password.text.length) {
        0 => context.t('Enter your password.'),
        < 8 when widget.isNew => context.t('Use at least 8 characters.'),
        _ => null,
      };
    });
    if (_phoneError != null || _passwordError != null) return;
    setState(() => _busy = true);
    final session = AppScope.of(context).session;
    try {
      await (widget.isNew ? session.register : session.signIn)(phone, _password.text);
      TextInput.finishAutofillContext();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        if (e.code == 'phone_taken') {
          _phoneError = context.t('${e.message} Sign in instead.');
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
      extendBodyBehindAppBar: isNew,
      appBar: AppBar(
        backgroundColor: isNew ? Colors.transparent : null,
        systemOverlayStyle: isNew ? SystemUiOverlayStyle.light : null,
        leading: BackIcon(color: isNew ? Colors.white : ink),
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
                    if (isNew)
                      const SizedBox(
                        height: 224,
                        child: DecoratedBox(
                          position: DecorationPosition.foreground,
                          decoration: BoxDecoration(
                            gradient: LinearGradient(
                              begin: Alignment.topCenter,
                              end: Alignment.center,
                              colors: [Color(0xf21c3049), Color(0x001c3049)],
                            ),
                          ),
                          child: Image(
                            image: AssetImage('assets/photos/pump.jpg'),
                            fit: BoxFit.cover,
                            excludeFromSemantics: true,
                          ),
                        ),
                      )
                    else
                      const Padding(
                        padding: EdgeInsets.fromLTRB(24, 24, 24, 0),
                        child: Align(
                          alignment: Alignment.centerLeft,
                          child: LogoMark(size: 88, bridge: Color(0xff6fb9dc)),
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
                                    ? context.t('Neighbours never see your phone number.')
                                    : context.t('Sign in to vote and follow your complaints.'),
                                style: t16.copyWith(color: iron),
                              ),
                            ],
                          ),
                          Labelled(
                            context.t('Phone number'),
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
                                onPressed: () => showDialog<void>(
                                  context: context,
                                  builder: (context) => AlertDialog(
                                    title: Text(context.t('Forgot your password?'), style: t20),
                                    content: Text(
                                      context.t(
                                        'This prototype cannot change it in the app. Ask the TakrarSetu team to set a new password.',
                                      ),
                                    ),
                                    actions: [
                                      TextButton(
                                        onPressed: () => Navigator.pop(context),
                                        child: Text(context.t('Close')),
                                      ),
                                    ],
                                  ),
                                ),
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
                    TextButton(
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
