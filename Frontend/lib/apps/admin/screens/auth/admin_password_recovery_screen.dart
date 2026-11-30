import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';

class AdminPasswordRecoveryScreen extends StatelessWidget {
  const AdminPasswordRecoveryScreen({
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
      eyebrow: 'Account recovery',
      headline: 'Reset your Admin password',
      description: 'Request a reset code, then set a new password for your administrative account.',
      environmentLabel: environmentLabel,
      icon: Icons.lock_reset_outlined,
      showBackButton: true,
      child: AuthPasswordRecoveryForm(
        initialEmail: initialEmail,
        onRequest: (email) async {
          await authService.requestPasswordReset(email: email);
        },
        onResend: (email) async {
          await authService.resendOtp(email: email, purpose: 'PASSWORD_RESET');
        },
        onConfirm: (email, otp, newPassword) =>
            authService.confirmPasswordReset(
              email: email,
              otp: otp,
              newPassword: newPassword,
            ),
        onCompleted: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
