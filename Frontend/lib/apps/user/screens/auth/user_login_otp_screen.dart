import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';

class UserLoginOtpScreen extends StatelessWidget {
  const UserLoginOtpScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    this.initialEmail = '',
  });

  final AuthService authService;
  final String environmentLabel;
  final String initialEmail;

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Passwordless sign in',
      headline: 'Sign in with a login code',
      description: 'Request a one-time code and enter it here. We never generate or validate codes inside the app.',
      environmentLabel: environmentLabel,
      icon: Icons.sms_outlined,
      showBackButton: true,
      child: AuthLoginOtpForm(
        initialEmail: initialEmail,
        onRequest: (email) async {
          await authService.requestLoginOtp(email: email);
        },
        onResend: (email) async {
          await authService.resendOtp(email: email, purpose: 'LOGIN_OTP');
        },
        onVerify: (email, otp) =>
            authService.verifyLoginOtp(email: email, otp: otp),
        onCompleted: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
