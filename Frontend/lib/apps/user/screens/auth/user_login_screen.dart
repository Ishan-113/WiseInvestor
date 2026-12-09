import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/authentication/authentication.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../information/data/information_repository.dart';
import '../../information/screens/information_hub_screen.dart';
import '../../navigation/user_routes.dart';

class UserLoginScreen extends StatefulWidget {
  const UserLoginScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    this.initialEmail = '',
    this.organizationContext,
    this.informationRepository,
    this.imageBaseUri,
  });

  final AuthService authService;
  final String environmentLabel;
  final String initialEmail;
  final OrganizationContextController? organizationContext;
  final InformationRepository? informationRepository;
  final Uri? imageBaseUri;

  @override
  State<UserLoginScreen> createState() => _UserLoginScreenState();
}

class _UserLoginScreenState extends State<UserLoginScreen> {
  int _selectedTab = 0;

  @override
  void initState() {
    super.initState();
    _scheduleLoadOrganizations();
  }

  @override
  void didUpdateWidget(covariant UserLoginScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      _scheduleLoadOrganizations();
    }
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

    return Scaffold(
      appBar: AppBar(title: const Text('WiseInvestor')),
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(
                AppSpacing.s16,
                AppSpacing.s12,
                AppSpacing.s16,
                0,
              ),
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 720),
                  child: _LoginTabBar(
                    selectedIndex: _selectedTab,
                    onSelected: (index) => setState(() => _selectedTab = index),
                  ),
                ),
              ),
            ),
            Expanded(
              child: _selectedTab == 0
                  ? _buildSignInTab(context, orgContext)
                  : _buildInformationTab(context, orgContext),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildSignInTab(
    BuildContext context,
    OrganizationContextController? orgContext,
  ) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    return AppResponsiveLayout(
      mobileBuilder: (_) => _signInContent(context, colorScheme, orgContext, 520),
      tabletBuilder: (_) => _signInContent(context, colorScheme, orgContext, 640),
      desktopBuilder: (_) =>
          _signInContent(context, colorScheme, orgContext, 720),
    );
  }

  Widget _signInContent(
    BuildContext context,
    ColorScheme colorScheme,
    OrganizationContextController? orgContext,
    double maxWidth,
  ) {
    final theme = Theme.of(context);

    return LayoutBuilder(
      builder: (context, constraints) {
        return SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.s16),
          child: ConstrainedBox(
            constraints: BoxConstraints(
              minHeight: (constraints.maxHeight - AppSpacing.s32)
                  .clamp(0.0, double.infinity)
                  .toDouble(),
            ),
            child: Center(
              child: ConstrainedBox(
                constraints: BoxConstraints(maxWidth: maxWidth),
                child: AppCard(
                  header: Row(
                    children: [
                      CircleAvatar(
                        backgroundColor: colorScheme.primaryContainer,
                        foregroundColor: colorScheme.onPrimaryContainer,
                        child: const Icon(Icons.trending_up_outlined),
                      ),
                      const SizedBox(width: AppSpacing.s12),
                      Expanded(
                        child: Text(
                          'User secure access',
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Semantics(
                        header: true,
                        child: Text(
                          'Sign in to your account',
                          style: theme.textTheme.headlineSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s8),
                      Text(
                        'Access your portfolio, research and recommendations with your WiseInvestor account.',
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s24),
                      AuthLoginForm(
                        initialEmail: widget.initialEmail,
                        headerContent: orgContext == null
                            ? null
                            : OrganizationSelectorField(controller: orgContext),
                        onSubmit: (email, password) async {
                          await widget.authService.login(
                            email: email,
                            password: password,
                            organizationSlug: orgContext?.selectedSlug,
                          );
                          orgContext?.syncFromAuthenticatedSession(
                            widget.authService.session,
                          );
                        },
                        onForgotPassword: () => Navigator.of(context).pushNamed(
                          UserRoutes.passwordRecovery,
                          arguments: widget.initialEmail,
                        ),
                        onOtpLogin: () => Navigator.of(context).pushNamed(
                          UserRoutes.loginOtp,
                          arguments: widget.initialEmail,
                        ),
                        onRegister: () => Navigator.of(
                          context,
                        ).pushNamed(UserRoutes.register),
                      ),
                      const SizedBox(height: AppSpacing.s16),
                      Align(
                        alignment: Alignment.center,
                        child: TextButton.icon(
                          onPressed: () {
                            if (widget.informationRepository != null ||
                                orgContext != null) {
                              setState(() => _selectedTab = 1);
                            } else {
                              Navigator.of(
                                context,
                              ).pushNamed(UserRoutes.informationHub);
                            }
                          },
                          icon: const Icon(Icons.info_outline_rounded),
                          label: const Text('Browse public information'),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _buildInformationTab(
    BuildContext context,
    OrganizationContextController? orgContext,
  ) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1040),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (orgContext != null)
                ListenableBuilder(
                  listenable: orgContext,
                  builder: (context, _) {
                    if (orgContext.selectedOrganization == null) {
                      return const SizedBox.shrink();
                    }
                    return Padding(
                      padding: const EdgeInsets.only(bottom: AppSpacing.s16),
                      child: AppCard(
                        padding: const EdgeInsets.all(AppSpacing.s16),
                        child: OrganizationSelectorField(
                          controller: orgContext,
                          label: 'Selected organization',
                          isRequired: false,
                        ),
                      ),
                    );
                  },
                ),
              InformationHubContent(
                repository: widget.informationRepository,
                imageBaseUri: widget.imageBaseUri,
                organizationContext: orgContext,
                promptActionLabel: 'Back to Sign In',
                onSelectOrganization: () => setState(() => _selectedTab = 0),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _LoginTabBar extends StatelessWidget {
  const _LoginTabBar({
    required this.selectedIndex,
    required this.onSelected,
  });

  final int selectedIndex;
  final ValueChanged<int> onSelected;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    return Container(
      padding: const EdgeInsets.all(AppSpacing.s4),
      decoration: BoxDecoration(
        color: colorScheme.surfaceContainerHighest.withValues(alpha: 0.45),
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: colorScheme.outlineVariant),
      ),
      child: Row(
        children: [
          Expanded(
            child: _TabButton(
              label: 'Sign In',
              icon: Icons.login_rounded,
              selected: selectedIndex == 0,
              onTap: () => onSelected(0),
            ),
          ),
          const SizedBox(width: AppSpacing.s4),
          Expanded(
            child: _TabButton(
              label: 'Information',
              icon: Icons.info_outline_rounded,
              selected: selectedIndex == 1,
              onTap: () => onSelected(1),
            ),
          ),
        ],
      ),
    );
  }
}

class _TabButton extends StatelessWidget {
  const _TabButton({
    required this.label,
    required this.icon,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final IconData icon;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    return Material(
      color: selected ? colorScheme.primary : Colors.transparent,
      borderRadius: AppRadius.smallAll,
      child: InkWell(
        onTap: onTap,
        borderRadius: AppRadius.smallAll,
        child: Padding(
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.s12,
            vertical: AppSpacing.s8,
          ),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                icon,
                size: 18,
                color: selected
                    ? colorScheme.onPrimary
                    : colorScheme.onSurfaceVariant,
              ),
              const SizedBox(width: AppSpacing.s8),
              Flexible(
                child: Text(
                  label,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelLarge?.copyWith(
                    color: selected
                        ? colorScheme.onPrimary
                        : colorScheme.onSurfaceVariant,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
