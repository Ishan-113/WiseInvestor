import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/authentication/authentication.dart';

class UserRegistrationOtpScreen extends StatelessWidget {
  const UserRegistrationOtpScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.email,
    this.initialCooldownSeconds = 0,
    this.organizationContext,
    this.lockedOrganization,
  });

  final AuthService authService;
  final String environmentLabel;
  final String email;
  final int initialCooldownSeconds;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? lockedOrganization;

  @override
  Widget build(BuildContext context) {
    final orgContext = organizationContext;

    return AuthScreenScaffold(
      appBarTitle: lockedOrganization?.name ?? 'WiseInvestor',
      eyebrow: 'Verify your account',
      headline: 'Confirm your email',
      description:
          'Enter the code sent to your email address to activate your account.',
      icon: Icons.mark_email_read_outlined,
      showBackButton: true,
      child: AuthOtpForm(
        email: email,
        purposeDescription: 'registration',
        initialCooldownSeconds: initialCooldownSeconds,
        verifyLabel: 'Verify and sign in',
        verifySemanticsLabel: 'Verify registration code and sign in',
        headerContent: lockedOrganization != null
            ? OrganizationContextBadge(organization: lockedOrganization)
            : orgContext == null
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
        onVerify: (email, otp) => authService.verifyOtp(
          email: email,
          otp: otp,
          purpose: 'REGISTER_VERIFY',
          organizationSlug:
              lockedOrganization?.slug ?? orgContext?.selectedSlug,
        ),
        onResend: (email) async {
          await authService.resendOtp(email: email, purpose: 'REGISTER_VERIFY');
        },
        onChangeEmail: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
