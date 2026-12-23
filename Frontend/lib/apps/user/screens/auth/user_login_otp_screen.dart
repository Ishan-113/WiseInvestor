import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/authentication/authentication.dart';

class UserLoginOtpScreen extends StatelessWidget {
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
  Widget build(BuildContext context) {
    final navigator = Navigator.of(context);
    return AuthScreenScaffold(
      appBarTitle: lockedOrganization?.name ?? 'WiseInvestor',
      eyebrow: 'Step 2 of 2',
      headline: 'Verify your sign-in',
      description:
          'Your password was accepted. Enter the code from your email.',
      icon: Icons.mark_email_read_outlined,
      showBackButton: true,
      child: AuthOtpForm(
        email: email,
        initialCooldownSeconds: AuthErrorMessage.defaultCooldownSeconds,
        verifyLabel: 'Verify and sign in',
        purposeDescription: 'sign-in',
        onResend: (_) => authService.requestLoginOtp(
          email: email,
          challenge: challenge,
          organizationSlug: organizationSlug,
        ),
        onVerify: (_, otp) async {
          await authService.verifyLoginOtp(
            email: email,
            challenge: challenge,
            otp: otp,
            organizationSlug: organizationSlug,
          );
          organizationContext?.syncFromAuthenticatedSession(
            authService.session,
          );
          if (context.mounted) navigator.maybePop();
        },
      ),
    );
  }
}
