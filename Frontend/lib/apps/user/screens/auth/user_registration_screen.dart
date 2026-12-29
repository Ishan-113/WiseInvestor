import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/authentication/authentication.dart';
import '../../navigation/user_routes.dart';
import '../../information/widgets/tenant_policy_links.dart';

class UserRegistrationScreen extends StatefulWidget {
  const UserRegistrationScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    this.organizationContext,
    this.lockedOrganization,
  });

  final AuthService authService;
  final String environmentLabel;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? lockedOrganization;

  @override
  State<UserRegistrationScreen> createState() => _UserRegistrationScreenState();
}

class _UserRegistrationScreenState extends State<UserRegistrationScreen> {
  @override
  void initState() {
    super.initState();
    final orgContext = widget.organizationContext;
    if (widget.lockedOrganization == null &&
        orgContext != null &&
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
      appBarTitle: widget.lockedOrganization?.name ?? 'Intuvane',
      showPlatformMark: widget.lockedOrganization == null,
      eyebrow: 'Create your account',
      headline: 'Register for ${widget.lockedOrganization?.name ?? 'Intuvane'}',
      description: 'Create an account with your email, then verify the six-digit code we send you.',
      icon: Icons.person_add_outlined,
      showBackButton: true,
      child: AuthRegistrationForm(
        policyContent: widget.lockedOrganization != null || orgContext == null
            ? TenantPolicyLinks(
                organizationSlug: widget.lockedOrganization?.slug,
              )
            : ListenableBuilder(
                listenable: orgContext,
                builder: (_, _) => TenantPolicyLinks(
                  organizationSlug: orgContext.selectedSlug,
                ),
              ),
        headerContent: widget.lockedOrganization != null || orgContext == null
            ? null
            : OrganizationSelectorField(
                controller: orgContext,
                isRequired: true,
                helperText: 'Selected organization context is preserved across sign up.',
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
                organizationSlug:
                    widget.lockedOrganization?.slug ?? orgContext?.selectedSlug,
              );
              if (context.mounted) {
                await Navigator.of(context).pushNamed(
                  widget.lockedOrganization == null
                      ? UserRoutes.registerOtp
                      : UserRoutes.tenant(
                          widget.lockedOrganization!.slug,
                          UserRoutes.registerOtp,
                        ),
                  arguments: email,
                );
              }
            },
        onSignIn: () => widget.lockedOrganization == null
            ? Navigator.of(context).maybePop()
            : Navigator.of(context).pushReplacementNamed(
                UserRoutes.tenant(
                  widget.lockedOrganization!.slug,
                  UserRoutes.login,
                ),
              ),
      ),
    );
  }
}
