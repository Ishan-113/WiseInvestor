import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_error_message.dart';
import 'auth_validators.dart';

/// Two-step password recovery form backed by the backend OTP endpoints.
class AuthPasswordRecoveryForm extends StatefulWidget {
  const AuthPasswordRecoveryForm({
    super.key,
    required this.onRequest,
    required this.onResend,
    required this.onConfirm,
    required this.onCompleted,
    this.headerContent,
    this.initialEmail = '',
  });

  final Future<void> Function(String email) onRequest;
  final Future<void> Function(String email) onResend;
  final Future<void> Function(String email, String otp, String newPassword)
  onConfirm;
  final VoidCallback onCompleted;
  final Widget? headerContent;
  final String initialEmail;

  @override
  State<AuthPasswordRecoveryForm> createState() =>
      _AuthPasswordRecoveryFormState();
}

class _AuthPasswordRecoveryFormState extends State<AuthPasswordRecoveryForm> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _email = TextEditingController();
  final TextEditingController _otp = TextEditingController();
  final TextEditingController _password = TextEditingController();
  final TextEditingController _confirmPassword = TextEditingController();
  Timer? _cooldownTimer;
  Timer? _completionTimer;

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
    _completionTimer?.cancel();
    _email.dispose();
    _otp.dispose();
    _password.dispose();
    _confirmPassword.dispose();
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
                  'If an active account exists, a reset code has been sent to ${_email.text.trim()}.',
              variant: AppFeedbackVariant.info,
            ),
            const SizedBox(height: AppSpacing.s16),
            AppTextField(
              controller: _otp,
              label: 'Reset code',
              hintText: '000000',
              isRequired: true,
              keyboardType: TextInputType.number,
              textInputAction: TextInputAction.next,
              enabled: !_isBusy,
              validator: AuthValidators.otp,
              semanticsLabel: 'Six digit password reset code',
              onChanged: _onOtpChanged,
            ),
            const SizedBox(height: AppSpacing.s12),
            AppPasswordTextField(
              controller: _password,
              label: 'New password',
              isRequired: true,
              helperText: 'At least 8 characters. Additional strength rules apply on the server.',
              textInputAction: TextInputAction.next,
              validator: (value) =>
                  AuthValidators.password(value, label: 'New password'),
              semanticsLabel: 'New password',
            ),
            const SizedBox(height: AppSpacing.s12),
            AppPasswordTextField(
              controller: _confirmPassword,
              label: 'Confirm new password',
              hintText: 'Re-enter new password',
              isRequired: true,
              textInputAction: TextInputAction.done,
              validator: (value) =>
                  AuthValidators.confirmPassword(value, _password.text),
              semanticsLabel: 'Confirm new password',
              onSubmitted: (_) => _submit(),
            ),
          ],
          const SizedBox(height: AppSpacing.s24),
          AppButton(
            text: _hasRequestedCode ? 'Reset password' : 'Send reset code',
            semanticsLabel: _hasRequestedCode
                ? 'Submit new password'
                : 'Request password reset code',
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
                    : 'Resend password reset code',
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
        await widget.onConfirm(email, _otp.text.trim(), _password.text);
        if (!mounted) return;
        setState(
          () => _success = 'Password updated. Sign in with your new password.',
        );
        _completionTimer = Timer(const Duration(milliseconds: 900), () {
          if (mounted) widget.onCompleted();
        });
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
      if (mounted) {
        setState(() => _success = 'A new reset code has been sent.');
      }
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
