import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/authentication/authentication.dart';

class UserPasswordRecoveryScreen extends StatelessWidget {
  const UserPasswordRecoveryScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    this.initialEmail = '',
    this.organizationContext,
  });

  final AuthService authService;
  final String environmentLabel;
  final String initialEmail;
  final OrganizationContextController? organizationContext;

  @override
  Widget build(BuildContext context) {
    final orgContext = organizationContext;

    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Account recovery',
      headline: 'Reset your password',
      description:
          'Request a reset code, then choose a new password for your account.',
      icon: Icons.lock_reset_outlined,
      showBackButton: true,
      child: AuthPasswordRecoveryForm(
        initialEmail: initialEmail,
        headerContent: orgContext == null
            ? null
            : ListenableBuilder(
                listenable: orgContext,
                builder: (context, _) {
                  if (orgContext.selectedOrganization == null) {
                    return const SizedBox.shrink();
                  }
                  return OrganizationContextBadge(
                    organization: orgContext.selectedOrganization,
                  );
                },
              ),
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
