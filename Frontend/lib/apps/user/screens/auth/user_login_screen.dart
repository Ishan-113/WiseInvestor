import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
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
    this.lockedOrganization,
    this.informationRepository,
    this.imageBaseUri,
  });

  final AuthService authService;
  final String environmentLabel;
  final String initialEmail;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? lockedOrganization;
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
    if (widget.lockedOrganization != null ||
        orgContext == null ||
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
      appBar: AppBar(
        title: widget.lockedOrganization == null
            ? const IntuvaneBrandTitle()
            : Text(widget.lockedOrganization!.name),
      ),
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
      mobileBuilder: (_) => _signInContent(
        context,
        colorScheme,
        orgContext,
        520,
        isDesktop: false,
      ),
      tabletBuilder: (_) => _signInContent(
        context,
        colorScheme,
        orgContext,
        640,
        isDesktop: false,
      ),
      desktopBuilder: (_) => _signInContent(
        context,
        colorScheme,
        orgContext,
        1140,
        isDesktop: true,
      ),
    );
  }

  Widget _signInContent(
    BuildContext context,
    ColorScheme colorScheme,
    OrganizationContextController? orgContext,
    double maxWidth, {
    required bool isDesktop,
  }) {
    final theme = Theme.of(context);

    final authCard = AppCard(
      header: Row(
        children: [
          CircleAvatar(
            backgroundColor: colorScheme.primaryContainer,
            foregroundColor: colorScheme.onPrimaryContainer,
            child: widget.lockedOrganization == null
                ? const IntuvaneMark(size: 32)
                : const Icon(Icons.trending_up_outlined),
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
            'Access your portfolio, research and recommendations with your ${widget.lockedOrganization?.name ?? 'Intuvane'} account.',
            style: theme.textTheme.bodyMedium?.copyWith(
              color: colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: AppSpacing.s24),
          AuthLoginForm(
            initialEmail: widget.initialEmail,
            submittingLabel: 'Preparing verification code…',
            headerContent:
                widget.lockedOrganization != null || orgContext == null
                ? null
                : OrganizationSelectorField(controller: orgContext),
            onSubmit: (email, password) async {
              final organizationSlug =
                  widget.lockedOrganization?.slug ?? orgContext?.selectedSlug;
              final challenge = await widget.authService.login(
                email: email,
                password: password,
                organizationSlug: organizationSlug,
              );
              if (!context.mounted) return;
              Navigator.of(context).pushNamed(
                widget.lockedOrganization == null
                    ? UserRoutes.loginOtp
                    : UserRoutes.tenant(
                        widget.lockedOrganization!.slug,
                        UserRoutes.loginOtp,
                      ),
                arguments: (
                  email: email,
                  challenge: challenge,
                  organizationSlug: organizationSlug,
                ),
              );
            },
            onForgotPassword: () => Navigator.of(context).pushNamed(
              widget.lockedOrganization == null
                  ? UserRoutes.passwordRecovery
                  : UserRoutes.tenant(
                      widget.lockedOrganization!.slug,
                      UserRoutes.passwordRecovery,
                    ),
              arguments: widget.initialEmail,
            ),
            onRegister: () => Navigator.of(context).pushNamed(
              widget.lockedOrganization == null
                  ? UserRoutes.register
                  : UserRoutes.tenant(
                      widget.lockedOrganization!.slug,
                      UserRoutes.register,
                    ),
            ),
          ),
          const SizedBox(height: AppSpacing.s12),
          Align(
            alignment: Alignment.center,
            child: TextButton.icon(
              onPressed: () {
                if (widget.informationRepository != null ||
                    orgContext != null) {
                  setState(() => _selectedTab = 1);
                } else {
                  Navigator.of(context).pushNamed(UserRoutes.informationHub);
                }
              },
              icon: const Icon(Icons.info_outline_rounded),
              label: const Text('Browse public information'),
            ),
          ),
        ],
      ),
    );

    return LayoutBuilder(
      builder: (context, constraints) {
        final availableWidth = constraints.maxWidth - AppSpacing.s48;
        final formWidth = isDesktop ? 520.0 : maxWidth;
        return SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.s24),
          child: ConstrainedBox(
            constraints: BoxConstraints(
              minHeight: (constraints.maxHeight - AppSpacing.s48)
                  .clamp(0.0, double.infinity)
                  .toDouble(),
            ),
            child: Center(
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  maxWidth: formWidth.clamp(0.0, availableWidth),
                ),
                child: authCard,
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
              if (widget.lockedOrganization == null && orgContext != null)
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
                organizationContext: widget.lockedOrganization == null
                    ? orgContext
                    : null,
                organization: widget.lockedOrganization,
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
  const _LoginTabBar({required this.selectedIndex, required this.onSelected});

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
