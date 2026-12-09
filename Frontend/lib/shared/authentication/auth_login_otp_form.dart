import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_error_message.dart';
import 'auth_validators.dart';

/// Shared passwordless login form for the backend login-OTP endpoints.
class AuthLoginOtpForm extends StatefulWidget {
  const AuthLoginOtpForm({
    super.key,
    required this.onRequest,
    required this.onResend,
    required this.onVerify,
    this.onCompleted,
    this.headerContent,
    this.initialEmail = '',
  });

  final Future<void> Function(String email) onRequest;
  final Future<void> Function(String email) onResend;
  final Future<void> Function(String email, String otp) onVerify;
  final VoidCallback? onCompleted;
  final Widget? headerContent;
  final String initialEmail;

  @override
  State<AuthLoginOtpForm> createState() => _AuthLoginOtpFormState();
}

class _AuthLoginOtpFormState extends State<AuthLoginOtpForm> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _email = TextEditingController();
  final TextEditingController _otp = TextEditingController();
  Timer? _cooldownTimer;

  bool _hasRequestedCode = false;
  bool _isBusy = false;
  int _cooldownSeconds = 0;
  String? _error;
  String? _success;

  @override
  void initState() {
    super.initState();
    _email.text = widget.initialEmail;
  }

  @override
  void dispose() {
    _cooldownTimer?.cancel();
    _email.dispose();
    _otp.dispose();
    super.dispose();
  }

  bool get _canResend => _cooldownSeconds == 0 && !_isBusy && _hasRequestedCode;

  @override
  Widget build(BuildContext context) {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.s16),
              child: AppFeedbackBanner(
                message: _error!,
                variant: AppFeedbackVariant.error,
                onDismiss: () => setState(() => _error = null),
              ),
            ),
          if (_success != null)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.s16),
              child: AppFeedbackBanner(
                message: _success!,
                variant: AppFeedbackVariant.success,
                onDismiss: () => setState(() => _success = null),
              ),
            ),
          if (widget.headerContent != null) ...<Widget>[
            widget.headerContent!,
            const SizedBox(height: AppSpacing.s16),
          ],
          AppTextField(
            controller: _email,
            label: 'Email Address',
            hintText: 'you@example.com',
            isRequired: true,
            enabled: !_hasRequestedCode,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            validator: AuthValidators.email,
            semanticsLabel: 'Email Address',
          ),
          if (_hasRequestedCode) ...<Widget>[
            const SizedBox(height: AppSpacing.s16),
            AppFeedbackBanner(
              message:
                  'If a verified account exists, a login code has been sent to ${_email.text.trim()}.',
              variant: AppFeedbackVariant.info,
            ),
            const SizedBox(height: AppSpacing.s16),
            AppTextField(
              controller: _otp,
              label: 'Login code',
              hintText: '000000',
              isRequired: true,
              keyboardType: TextInputType.number,
              textInputAction: TextInputAction.done,
              enabled: !_isBusy,
              validator: AuthValidators.otp,
              semanticsLabel: 'Six digit login code',
              onChanged: _onOtpChanged,
              onSubmitted: (_) => _submit(),
            ),
          ],
          const SizedBox(height: AppSpacing.s24),
          AppButton(
            text: _hasRequestedCode ? 'Verify and sign in' : 'Send login code',
            semanticsLabel: _hasRequestedCode
                ? 'Verify login code and sign in'
                : 'Request login code',
            isFullWidth: true,
            size: AppButtonSize.large,
            isLoading: _isBusy,
            onPressed: _submit,
          ),
          if (_hasRequestedCode)
            Padding(
              padding: const EdgeInsets.only(top: AppSpacing.s12),
              child: AppButton(
                text: _cooldownSeconds > 0
                    ? 'Resend in ${_cooldownSeconds}s'
                    : 'Resend code',
                semanticsLabel: _cooldownSeconds > 0
                    ? 'Resend code unavailable for $_cooldownSeconds seconds'
                    : 'Resend login code',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                enabled: _canResend,
                onPressed: _resend,
              ),
            ),
        ],
      ),
    );
  }

  void _onOtpChanged(String value) {
    final sanitized = AuthValidators.sanitizeOtp(value);
    if (sanitized == value) return;
    _otp.value = _otp.value.copyWith(
      text: sanitized,
      selection: TextSelection.collapsed(offset: sanitized.length),
    );
  }

  Future<void> _submit() async {
    if (_isBusy) return;
    FocusManager.instance.primaryFocus?.unfocus();
    if (!_formKey.currentState!.validate()) return;

    setState(() {
      _isBusy = true;
      _error = null;
      _success = null;
    });

    try {
      final email = _email.text.trim();
      if (_hasRequestedCode) {
        await widget.onVerify(email, _otp.text.trim());
        widget.onCompleted?.call();
      } else {
        await widget.onRequest(email);
        if (!mounted) return;
        setState(() => _hasRequestedCode = true);
        _startCooldown(AuthErrorMessage.defaultCooldownSeconds);
      }
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = AuthErrorMessage.from(error));
      if (AuthErrorMessage.isCooldown(error)) {
        _startCooldown(AuthErrorMessage.retryAfterSeconds(error));
      }
    } finally {
      if (mounted) setState(() => _isBusy = false);
    }
  }

  Future<void> _resend() async {
    if (!_canResend) return;
    setState(() {
      _isBusy = true;
      _error = null;
      _success = null;
    });

    try {
      await widget.onResend(_email.text.trim());
      if (mounted) setState(() => _success = 'A new login code has been sent.');
      _startCooldown(AuthErrorMessage.defaultCooldownSeconds);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = AuthErrorMessage.from(error));
      if (AuthErrorMessage.isCooldown(error)) {
        _startCooldown(AuthErrorMessage.retryAfterSeconds(error));
      }
    } finally {
      if (mounted) setState(() => _isBusy = false);
    }
  }

  void _startCooldown(int seconds) {
    _cooldownTimer?.cancel();
    if (!mounted) return;
    setState(() => _cooldownSeconds = seconds);
    if (seconds <= 0) return;
    _cooldownTimer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      setState(() {
        _cooldownSeconds--;
        if (_cooldownSeconds <= 0) {
          _cooldownSeconds = 0;
          timer.cancel();
        }
      });
    });
  }
}
