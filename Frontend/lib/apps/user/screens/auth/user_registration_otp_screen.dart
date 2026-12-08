import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';

class UserRegistrationOtpScreen extends StatelessWidget {
  const UserRegistrationOtpScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.email,
    this.initialCooldownSeconds = 0,
  });

  final AuthService authService;
  final String environmentLabel;
  final String email;
  final int initialCooldownSeconds;

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Verify your account',
      headline: 'Confirm your email',
      description:
          'Enter the code sent to your email address to activate your account.',
      environmentLabel: environmentLabel,
      icon: Icons.mark_email_read_outlined,
      showBackButton: true,
      child: AuthOtpForm(
        email: email,
        purposeDescription: 'registration',
        initialCooldownSeconds: initialCooldownSeconds,
        verifyLabel: 'Verify and sign in',
        verifySemanticsLabel: 'Verify registration code and sign in',
        onVerify: (email, otp) => authService.verifyOtp(
          email: email,
          otp: otp,
          purpose: 'REGISTER_VERIFY',
        ),
        onResend: (email) async {
          await authService.resendOtp(email: email, purpose: 'REGISTER_VERIFY');
        },
        onChangeEmail: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
