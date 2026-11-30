import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';

class AdminLoginOtpScreen extends StatelessWidget {
  const AdminLoginOtpScreen({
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
      appBarTitle: 'WiseInvestor Admin',
      eyebrow: 'Administrative access',
      headline: 'Admin login code',
      description: 'Enter the one-time code sent to a verified account with ADMIN permissions.',
      environmentLabel: environmentLabel,
      icon: Icons.admin_panel_settings_outlined,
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
