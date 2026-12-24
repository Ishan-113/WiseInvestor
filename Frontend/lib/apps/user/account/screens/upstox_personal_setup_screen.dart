import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../../shared/components/components.dart';
import '../../shared/broker_boundary.dart';
import '../widgets/broker_setup_layout.dart';

/// Local, account-holder-only OAuth pilot. No broker passwords or trading.
class UpstoxPersonalSetupScreen extends StatefulWidget {
  const UpstoxPersonalSetupScreen({
    super.key,
    required this.repository,
    required this.redirectUrl,
    this.accountId,
    this.initialAlias,
    this.initialClientId,
  });
  final BrokerConnectionRepository repository;
  final String redirectUrl;
  final String? accountId, initialAlias, initialClientId;

  @override
  State<UpstoxPersonalSetupScreen> createState() =>
      _UpstoxPersonalSetupScreenState();
}

class _UpstoxPersonalSetupScreenState extends State<UpstoxPersonalSetupScreen> {
  final _client = TextEditingController();
  final _alias = TextEditingController();
  final _apiKey = TextEditingController();
  final _secret = TextEditingController();
  final _code = TextEditingController();
  final _state = TextEditingController();
  String? _attempt;
  String? _expectedState;
  Uri? _login;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _client.text = widget.initialClientId ?? '';
    _alias.text = widget.initialAlias ?? '';
  }

  @override
  void dispose() {
    for (final controller in [
      _client,
      _alias,
      _apiKey,
      _secret,
      _code,
      _state,
    ]) {
      controller.clear();
      controller.dispose();
    }
    super.dispose();
  }

  Map<String, dynamic> get _details => {
    'broker_client_id': _client.text.trim(),
    'account_alias': _alias.text.trim(),
    'api_key': _apiKey.text.trim(),
    'api_secret': _secret.text.trim(),
    if (widget.accountId != null && int.tryParse(widget.accountId!) != null)
      'account_id': int.parse(widget.accountId!),
  };

  void _invalidate() {
    _attempt = null;
    _expectedState = null;
    _login = null;
    _code.clear();
    _state.clear();
  }

  bool get _validRedirect {
    final uri = Uri.tryParse(widget.redirectUrl);
    return uri != null &&
        uri.scheme == 'http' &&
        uri.host == '127.0.0.1' &&
        uri.port == 5173 &&
        uri.path == '/upstox-personal-callback.html' &&
        !uri.hasQuery &&
        !uri.hasFragment &&
        uri.userInfo.isEmpty;
  }

  Future<void> _start() async {
    if (_busy) return;
    if (!_validRedirect ||
        [_client, _apiKey, _secret].any((c) => c.text.trim().isEmpty)) {
      setState(
        () => _error = 'Enter your Upstox user ID, app key and secret; confirm the local redirect URL.',
      );
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _invalidate();
    });
    try {
      final result = await widget.repository.startUpstoxPersonal(_details);
      final uri = Uri.tryParse(result['login_url']?.toString() ?? '');
      final attempt = result['attempt_id']?.toString() ?? '';
      final state = result['state']?.toString() ?? '';
      if (uri == null ||
          uri.scheme != 'https' ||
          uri.host != 'api.upstox.com' ||
          uri.port != 443 ||
          uri.userInfo.isNotEmpty ||
          uri.path != '/v2/login/authorization/dialog' ||
          uri.hasFragment ||
          state.isEmpty ||
          attempt != state ||
          uri.queryParametersAll['state']?.length != 1 ||
          uri.queryParameters['state'] != state) {
        throw StateError('Invalid authorization response');
      }
      if (!mounted) return;
      setState(() {
        _login = uri;
        _attempt = attempt;
        _expectedState = state;
      });
    } catch (_) {
      if (mounted)
        setState(
          () => _error = 'Could not prepare personal Upstox sign-in. Check the app details and local pilot enrollment.',
        );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openLogin() async {
    final url = _login;
    if (url == null || _busy) return;
    try {
      if (await launchUrl(
        url,
        mode: LaunchMode.externalApplication,
        webOnlyWindowName: '_blank',
      ))
        return;
    } catch (_) {}
    if (mounted)
      setState(
        () => _error = 'Could not open the official Upstox sign-in page.',
      );
  }

  Future<void> _finish() async {
    if (_busy || _attempt == null) return;
    final code = _code.text.trim();
    final state = _state.text.trim();
    if (code.isEmpty || state.isEmpty || state != _expectedState) {
      setState(
        () => _error = 'The returned state does not match this sign-in. Copy both values from the original callback.',
      );
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final account = await widget.repository.finishUpstoxPersonal({
        ..._details,
        'attempt_id': _attempt,
        'code': code,
        'state': state,
      });
      if (!mounted) return;
      // Let PopScope permit the completed route to close.
      setState(() {
        _busy = false;
        _invalidate();
      });
      _apiKey.clear();
      _secret.clear();
      if (mounted) Navigator.of(context).pop(account);
    } catch (_) {
      if (mounted)
        setState(() {
          _invalidate();
          _error = 'Upstox did not verify the account. Start fresh with your own matching app and new authorization code.';
        });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _field(
    String key,
    String label,
    TextEditingController controller, {
    bool sensitive = false,
    bool credentials = true,
  }) => TextField(
    key: ValueKey(key),
    controller: controller,
    enabled: !_busy,
    obscureText: sensitive,
    enableSuggestions: !sensitive,
    autocorrect: !sensitive,
    decoration: InputDecoration(labelText: label),
    onChanged: credentials
        ? (_) {
            if (_attempt != null) setState(_invalidate);
          }
        : null,
  );

  @override
  Widget build(BuildContext context) => BrokerSetupPage(
    title: 'Personal Upstox setup',
    busy: _busy,
    content: BrokerSetupStack(
      children: [
        const Text(
          'Private local account-holder pilot. Your own Upstox app only; portfolio access, no order submission. Never enter your Upstox password, PIN or OTP here.',
        ),
        if (_error != null)
          Text(
            _error!,
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        BrokerSetupStepCard(
          number: 1,
          title: 'Create your personal app',
          children: [
            const Text(
              'In Upstox My Apps, create your own API app and register this exact redirect URL if accepted by Upstox. Leave optional order postbacks blank.',
            ),
            BrokerCopyBox(
              label: 'Redirect URL',
              value: widget.redirectUrl,
              copyLabel: 'Copy Upstox Redirect URL',
              copiedMessage: 'Redirect URL copied.',
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: AppButton(
                text: 'Open Upstox My Apps',
                variant: AppButtonVariant.outlined,
                onPressed: _busy
                    ? null
                    : () async {
                        try {
                          await launchUrl(
                            Uri.https('account.upstox.com', '/developer/apps'),
                            mode: LaunchMode.externalApplication,
                          );
                        } catch (_) {
                          if (mounted)
                            setState(
                              () => _error = 'Could not open Upstox My Apps.',
                            );
                        }
                      },
              ),
            ),
            _field('upstox-personal-client', 'Upstox user ID', _client),
            _field('upstox-personal-alias', 'Account alias (optional)', _alias),
            _field(
              'upstox-personal-key',
              'Personal API key',
              _apiKey,
              sensitive: true,
            ),
            _field(
              'upstox-personal-secret',
              'Personal API secret',
              _secret,
              sensitive: true,
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: AppButton(
                text: 'Generate sign-in link',
                onPressed: _busy ? null : _start,
              ),
            ),
          ],
        ),
        BrokerSetupStepCard(
          number: 2,
          title: 'Sign in on Upstox',
          children: [
            const Text(
              'Use the official hosted page. A new authorization attempt is bound to your current membership and app details.',
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: AppButton(
                text: 'Open Upstox sign-in',
                onPressed: _busy || _login == null ? null : _openLogin,
              ),
            ),
          ],
        ),
        if (_attempt != null)
          BrokerSetupStepCard(
            number: 3,
            title: 'Verify return and connect',
            children: [
              const Text(
                'The local return page shows the authorization code and state. Copy both to this same tab; never share them in chat.',
              ),
              _field(
                'upstox-personal-code',
                'One-time authorization code',
                _code,
                sensitive: true,
                credentials: false,
              ),
              _field(
                'upstox-personal-state',
                'Returned state',
                _state,
                sensitive: true,
                credentials: false,
              ),
            ],
          ),
      ],
    ),
    actions: [
      AppButton(
        text: 'Cancel',
        variant: AppButtonVariant.outlined,
        onPressed: _busy ? null : () => Navigator.of(context).pop(),
      ),
      AppButton(
        text: 'Connect portfolio',
        onPressed: _busy || _attempt == null ? null : _finish,
      ),
    ],
  );
}
