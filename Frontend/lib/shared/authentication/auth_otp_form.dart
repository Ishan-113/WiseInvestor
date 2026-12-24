import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_error_message.dart';
import 'auth_validators.dart';

/// Shared six-digit OTP entry, verification and resend presentation.
///
/// Codes are never generated or validated in Flutter; this form only collects
/// the code and delegates verification/resend to the auth service callbacks.
class AuthOtpForm extends StatefulWidget {
  const AuthOtpForm({
    super.key,
    required this.email,
    required this.onVerify,
    required this.onResend,
    this.onChangeEmail,
    this.headerContent,
    this.initialCooldownSeconds = 0,
    this.verifyLabel = 'Verify code',
    this.verifySemanticsLabel = 'Verify code',
    this.purposeDescription = 'verification',
    this.deliveryMessage,
    this.resendSuccessMessage,
  });

  final String email;
  final Future<void> Function(String email, String otp) onVerify;
  final Future<void> Function(String email) onResend;
  final VoidCallback? onChangeEmail;
  final Widget? headerContent;
  final int initialCooldownSeconds;
  final String verifyLabel;
  final String verifySemanticsLabel;
  final String purposeDescription;
  final String? deliveryMessage;
  final String? resendSuccessMessage;

  @override
  State<AuthOtpForm> createState() => _AuthOtpFormState();
}

class _AuthOtpFormState extends State<AuthOtpForm> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _otp = TextEditingController();
  Timer? _cooldownTimer;

  bool _isVerifying = false;
  bool _isResending = false;
  int _cooldownSeconds = 0;
  String? _error;
  String? _success;

  @override
  void initState() {
    super.initState();
    _cooldownSeconds = widget.initialCooldownSeconds;
    if (_cooldownSeconds > 0) _startCooldownTimer();
  }

  @override
  void dispose() {
    _cooldownTimer?.cancel();
    _otp.dispose();
    super.dispose();
  }

  bool get _canResend =>
      _cooldownSeconds == 0 && !_isResending && !_isVerifying;

  @override
  Widget build(BuildContext context) {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (widget.headerContent != null) ...<Widget>[
            widget.headerContent!,
            const SizedBox(height: AppSpacing.s16),
          ],
          AppFeedbackBanner(
            message:
                widget.deliveryMessage ??
                'Enter the 6-digit ${widget.purposeDescription} code sent to ${widget.email}.',
            variant: AppFeedbackVariant.info,
          ),
          const SizedBox(height: AppSpacing.s16),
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
          AppTextField(
            controller: _otp,
            label: 'Verification code',
            hintText: '000000',
            isRequired: true,
            keyboardType: TextInputType.number,
            textInputAction: TextInputAction.done,
            enabled: !_isVerifying,
            validator: AuthValidators.otp,
            semanticsLabel: 'Six digit verification code',
            onChanged: _onOtpChanged,
            onSubmitted: (_) => _verify(),
          ),
          const SizedBox(height: AppSpacing.s24),
          AppButton(
            text: widget.verifyLabel,
            semanticsLabel: widget.verifySemanticsLabel,
            isFullWidth: true,
            size: AppButtonSize.large,
            isLoading: _isVerifying,
            onPressed: _verify,
          ),
          const SizedBox(height: AppSpacing.s12),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              AppButton(
                text: _cooldownSeconds > 0
                    ? 'Resend in ${_cooldownSeconds}s'
                    : 'Resend code',
                semanticsLabel: _cooldownSeconds > 0
                    ? 'Resend code unavailable for $_cooldownSeconds seconds'
                    : 'Resend verification code',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                enabled: _canResend,
                onPressed: _resend,
              ),
              if (widget.onChangeEmail != null)
                AppButton(
                  text: 'Use a different email',
                  semanticsLabel: 'Use a different email address',
                  variant: AppButtonVariant.text,
                  size: AppButtonSize.small,
                  onPressed: widget.onChangeEmail,
                ),
            ],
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

  Future<void> _verify() async {
    if (_isVerifying) return;
    FocusManager.instance.primaryFocus?.unfocus();
    if (!_formKey.currentState!.validate()) return;

    setState(() {
      _isVerifying = true;
      _error = null;
      _success = null;
    });

    try {
      await widget.onVerify(widget.email, _otp.text.trim());
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = AuthErrorMessage.from(error));
      if (AuthErrorMessage.isCooldown(error)) {
        _startCooldown(AuthErrorMessage.retryAfterSeconds(error));
      }
    } finally {
      if (mounted) setState(() => _isVerifying = false);
    }
  }

  Future<void> _resend() async {
    if (!_canResend) return;
    setState(() {
      _isResending = true;
      _error = null;
      _success = null;
    });

    try {
      await widget.onResend(widget.email);
      if (mounted) {
        setState(
          () => _success =
              widget.resendSuccessMessage ??
              'A new code has been sent if the account is eligible.',
        );
      }
      _startCooldown(AuthErrorMessage.defaultCooldownSeconds);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = AuthErrorMessage.from(error));
      if (AuthErrorMessage.isCooldown(error)) {
        _startCooldown(AuthErrorMessage.retryAfterSeconds(error));
      }
    } finally {
      if (mounted) setState(() => _isResending = false);
    }
  }

  void _startCooldown(int seconds) {
    _cooldownTimer?.cancel();
    if (!mounted) return;
    setState(() => _cooldownSeconds = seconds);
    if (seconds > 0) _startCooldownTimer();
  }

  void _startCooldownTimer() {
    _cooldownTimer?.cancel();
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
