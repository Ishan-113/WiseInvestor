import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/authentication/authentication.dart';

class UserLoginOtpScreen extends StatefulWidget {
  const UserLoginOtpScreen({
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
  State<UserLoginOtpScreen> createState() => _UserLoginOtpScreenState();
}

class _UserLoginOtpScreenState extends State<UserLoginOtpScreen> {
  @override
  void initState() {
    super.initState();
    _scheduleLoadOrganizations();
  }

  void _scheduleLoadOrganizations() {
    final orgContext = widget.organizationContext;
    if (orgContext == null ||
        orgContext.hasLoaded ||
        orgContext.isLoading ||
        !orgContext.canLoad) {
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        orgContext.ensureLoaded();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final orgContext = widget.organizationContext;

    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Passwordless sign in',
      headline: 'Sign in with a login code',
      description:
          'Request a one-time code and enter it here. We never generate or validate codes inside the app.',
      icon: Icons.sms_outlined,
      showBackButton: true,
      child: AuthLoginOtpForm(
        initialEmail: widget.initialEmail,
        headerContent: orgContext == null
            ? null
            : OrganizationSelectorField(controller: orgContext),
        onRequest: (email) async {
          await widget.authService.requestLoginOtp(
            email: email,
            organizationSlug: orgContext?.selectedSlug,
          );
        },
        onResend: (email) async {
          await widget.authService.resendOtp(email: email, purpose: 'LOGIN_OTP');
        },
        onVerify: (email, otp) async {
          await widget.authService.verifyLoginOtp(
            email: email,
            otp: otp,
            organizationSlug: orgContext?.selectedSlug,
          );
          orgContext?.syncFromAuthenticatedSession(widget.authService.session);
        },
        onCompleted: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
