import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/authentication/authentication.dart';

class UserLoginOtpScreen extends StatefulWidget {
  const UserLoginOtpScreen({
    super.key,
    required this.authService,
    required this.email,
    required this.challenge,
    this.organizationSlug,
    this.organizationContext,
    this.lockedOrganization,
  });

  final AuthService authService;
  final String email;
  final String challenge;
  final String? organizationSlug;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? lockedOrganization;

  @override
  State<UserLoginOtpScreen> createState() => _UserLoginOtpScreenState();
}

class _UserLoginOtpScreenState extends State<UserLoginOtpScreen> {
  Timer? _pollTimer;
  Timer? _challengeExpiry;
  String? _delivery;
  bool _polling = false;
  int _checks = 0;
  int _errors = 0;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    _startChecking();
  }

  void _startChecking() {
    _generation++;
    _pollTimer?.cancel();
    _challengeExpiry?.cancel();
    _delivery = widget.authService.loginDeliveryState(widget.challenge);
    _checks = 0;
    _errors = 0;
    _polling = false;
    if (_delivery == 'queued') {
      _pollTimer = Timer.periodic(
        const Duration(seconds: 3),
        (_) => _checkDelivery(),
      );
    }
    if (_delivery != null) {
      _challengeExpiry = Timer(
        Duration(
          seconds: widget.authService.loginDeliveryExpirySeconds(
            widget.challenge,
          ),
        ),
        () {
          if (!mounted) return;
          _generation++;
          _pollTimer?.cancel();
          setState(() => _delivery = 'expired');
        },
      );
    }
  }

  Future<void> _checkDelivery() async {
    if (!mounted || _polling) return;
    final generation = _generation;
    if (++_checks > 100) {
      setState(() => _delivery = 'unavailable');
      _pollTimer?.cancel();
      return;
    }
    _polling = true;
    try {
      final delivery = await widget.authService.pollLoginDelivery(
        email: widget.email,
        challenge: widget.challenge,
        organizationSlug: widget.organizationSlug,
      );
      if (!mounted || generation != _generation) return;
      _errors = 0;
      setState(() => _delivery = delivery);
      if (delivery != 'queued') _pollTimer?.cancel();
    } catch (_) {
      if (!mounted || generation != _generation) return;
      if (++_errors >= 3) {
        setState(() => _delivery = 'unavailable');
        _pollTimer?.cancel();
      }
    } finally {
      if (generation == _generation) _polling = false;
    }
  }

  @override
  void dispose() {
    _generation++;
    _pollTimer?.cancel();
    _challengeExpiry?.cancel();
    super.dispose();
  }

  String get _message => switch (_delivery) {
    'queued' => 'Your password is verified. We are sending your email code. You can enter it as soon as it arrives.',
    'sent' => 'The sign-in email was accepted by the mail server. Enter the code from your inbox.',
    'expired' => 'This sign-in attempt has expired. Go back and sign in again.',
    'failed' => 'The mail server could not send your code. Use Resend code when the cooldown finishes.',
    'unavailable' => 'Email delivery status is unavailable. Enter a received code or use Resend code after the cooldown.',
    _ => 'Enter the 6-digit sign-in code from your email.',
  };

  @override
  Widget build(BuildContext context) {
    final navigator = Navigator.of(context);
    return AuthScreenScaffold(
      appBarTitle: widget.lockedOrganization?.name ?? 'Intuvane',
      showPlatformMark: widget.lockedOrganization == null,
      eyebrow: 'Step 2 of 2',
      headline: 'Verify your sign-in',
      description:
          'Your password was accepted. Enter the code from your email.',
      icon: Icons.mark_email_read_outlined,
      showBackButton: true,
      child: AuthOtpForm(
        email: widget.email,
        initialCooldownSeconds: AuthErrorMessage.defaultCooldownSeconds,
        verifyLabel: 'Verify and sign in',
        purposeDescription: 'sign-in',
        deliveryMessage: _message,
        resendSuccessMessage: 'A new sign-in code has been requested. Check delivery status above.',
        onResend: (_) async {
          await widget.authService.requestLoginOtp(
            email: widget.email,
            challenge: widget.challenge,
            organizationSlug: widget.organizationSlug,
          );
          if (mounted) setState(_startChecking);
        },
        onVerify: (_, otp) async {
          await widget.authService.verifyLoginOtp(
            email: widget.email,
            challenge: widget.challenge,
            otp: otp,
            organizationSlug: widget.organizationSlug,
          );
          widget.organizationContext?.syncFromAuthenticatedSession(
            widget.authService.session,
          );
          if (context.mounted) navigator.maybePop();
        },
      ),
    );
  }
}
