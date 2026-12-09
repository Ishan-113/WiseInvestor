import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/authentication/authentication.dart';
import '../../navigation/user_routes.dart';

class UserRegistrationScreen extends StatefulWidget {
  const UserRegistrationScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    this.organizationContext,
  });

  final AuthService authService;
  final String environmentLabel;
  final OrganizationContextController? organizationContext;

  @override
  State<UserRegistrationScreen> createState() => _UserRegistrationScreenState();
}

class _UserRegistrationScreenState extends State<UserRegistrationScreen> {
  @override
  void initState() {
    super.initState();
    final orgContext = widget.organizationContext;
    if (orgContext != null &&
        !orgContext.hasLoaded &&
        !orgContext.isLoading &&
        orgContext.canLoad) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) {
          orgContext.ensureLoaded();
        }
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final orgContext = widget.organizationContext;

    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Create your account',
      headline: 'Register for WiseInvestor',
      description:
          'Create an account with your email, then verify the six-digit code we send you.',
      icon: Icons.person_add_outlined,
      showBackButton: true,
      child: AuthRegistrationForm(
        headerContent: orgContext == null
            ? null
            : OrganizationSelectorField(
                controller: orgContext,
                isRequired: true,
                helperText:
                    'Selected organization context is preserved across sign up.',
              ),
        onSubmit:
            ({
              required firstName,
              String lastName = '',
              required email,
              required password,
              String? mobile,
            }) async {
              await widget.authService.register(
                firstName: firstName,
                lastName: lastName,
                email: email,
                password: password,
                mobile: mobile,
                organizationSlug: orgContext?.selectedSlug,
              );
              if (context.mounted) {
                await Navigator.of(
                  context,
                ).pushNamed(UserRoutes.registerOtp, arguments: email);
              }
            },
        onSignIn: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
