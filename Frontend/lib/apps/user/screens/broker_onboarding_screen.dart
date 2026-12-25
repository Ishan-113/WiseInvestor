import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../../../shared/components/components.dart';
import '../../../shared/themes/app_spacing.dart';
import '../account/data/api_broker_repository.dart';
import '../account/widgets/broker_connections_section.dart';
import '../shared/broker_auth_launcher.dart';
import '../shared/broker_boundary.dart';

/// Offers broker setup before a paid strategy questionnaire or Free dashboard.
class BrokerOnboardingScreen extends StatefulWidget {
  const BrokerOnboardingScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.onOnboardingFinished,
    this.apiClient,
    this.brokerRepository,
    this.authLauncher,
    this.organizationContext,
    this.requiredConnection = false,
    this.onSkipPaid,
    this.onSignOut,
  });

  final AuthService authService;
  final String environmentLabel;
  final VoidCallback onOnboardingFinished;
  final ApiClient? apiClient;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final OrganizationContextController? organizationContext;
  final bool requiredConnection;
  final Future<void> Function()? onSkipPaid;
  final Future<void> Function()? onSignOut;

  @override
  State<BrokerOnboardingScreen> createState() => _BrokerOnboardingScreenState();
}

class _BrokerOnboardingScreenState extends State<BrokerOnboardingScreen> {
  late BrokerConnectionRepository _brokerRepository;
  bool _ownsBrokerRepository = false;
  int? _lastOrganizationId;
  bool _finishing = false;
  String? _finishError;

  @override
  void initState() {
    super.initState();
    _lastOrganizationId = widget.organizationContext?.selectedOrganization?.id;
    widget.organizationContext?.addListener(_onOrganizationContextChanged);
    _initRepository();
  }

  void _onOrganizationContextChanged() {
    if (!mounted) return;
    final nextOrgId = widget.organizationContext?.selectedOrganization?.id;
    if (nextOrgId == _lastOrganizationId) return;
    _lastOrganizationId = nextOrgId;
    if (_brokerRepository is ApiBrokerConnectionRepository) {
      _brokerRepository.refresh();
    }
  }

  void _initRepository() {
    if (widget.brokerRepository != null) {
      _brokerRepository = widget.brokerRepository!;
      _ownsBrokerRepository = false;
    } else if (widget.apiClient != null) {
      _brokerRepository = ApiBrokerConnectionRepository(
        apiClient: widget.apiClient!,
        organizationIdProvider: () =>
            widget.organizationContext?.selectedOrganization?.id,
      );
      _ownsBrokerRepository = true;
    } else {
      _brokerRepository = EmptyBrokerConnectionRepository();
      _ownsBrokerRepository = true;
    }

    if (_brokerRepository is ApiBrokerConnectionRepository &&
        !_brokerRepository.hasLoaded) {
      _brokerRepository.refresh();
    }
  }

  @override
  void didUpdateWidget(covariant BrokerOnboardingScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.organizationContext != oldWidget.organizationContext) {
      oldWidget.organizationContext?.removeListener(
        _onOrganizationContextChanged,
      );
      widget.organizationContext?.addListener(_onOrganizationContextChanged);
      _lastOrganizationId =
          widget.organizationContext?.selectedOrganization?.id;
    }
    if (widget.brokerRepository != oldWidget.brokerRepository ||
        widget.apiClient != oldWidget.apiClient ||
        widget.organizationContext != oldWidget.organizationContext) {
      if (_ownsBrokerRepository) {
        _brokerRepository.dispose();
      }
      _initRepository();
    }
  }

  @override
  void dispose() {
    widget.organizationContext?.removeListener(_onOrganizationContextChanged);
    if (_ownsBrokerRepository) {
      _brokerRepository.dispose();
    }
    super.dispose();
  }

  Future<void> _finishOnboarding() async {
    if (!widget.requiredConnection) {
      await _skipOnboarding();
      return;
    }
    if (_finishing) return;
    final client = widget.apiClient;
    final orgId = widget.organizationContext?.selectedOrganization?.id;
    if (client == null || orgId == null) {
      setState(
        () => _finishError =
            'Organization or connection service unavailable. Sign in again.',
      );
      return;
    }
    setState(() {
      _finishing = true;
      _finishError = null;
    });
    try {
      final current = await client.get(
        'recommendations/strategy-preferences/',
        headers: {'X-Organization-ID': orgId.toString()},
      );
      if (!mounted) return;
      if (current is! Map || current['broker_required'] != false) {
        setState(
          () => _finishError =
              'Connect and authorize a supported broker before continuing.',
        );
        return;
      }
      widget.onOnboardingFinished();
    } catch (_) {
      if (mounted)
        setState(
          () => _finishError =
              'Unable to verify your broker connection. Try again.',
        );
    } finally {
      if (mounted) setState(() => _finishing = false);
    }
  }

  Future<void> _skipOnboarding() async {
    if (widget.requiredConnection) {
      if (_finishing || widget.onSkipPaid == null) return;
      setState(() {
        _finishing = true;
        _finishError = null;
      });
      try {
        await widget.onSkipPaid!();
      } catch (_) {
        if (mounted) {
          setState(
            () => _finishError = 'Could not save your choice. Try again.',
          );
        }
      } finally {
        if (mounted) setState(() => _finishing = false);
      }
      return;
    }
    final userEmail =
        widget.authService.session.user?['email']?.toString() ??
        widget.authService.session.user?['username']?.toString() ??
        'default_user';
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool('broker_onboarding_skipped_$userEmail', true);
    } catch (_) {}
    widget.onOnboardingFinished();
  }

  @override
  Widget build(BuildContext context) {
    final organization = widget.organizationContext?.selectedOrganization?.name;
    return Scaffold(
      appBar: AppBar(
        title: Text(
          organization == null
              ? 'Broker Onboarding'
              : '$organization | Broker Onboarding',
        ),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: AppSpacing.s16),
            child: widget.requiredConnection
                ? TextButton(
                    onPressed: widget.onSignOut ?? widget.authService.logout,
                    child: const Text('Sign out'),
                  )
                : TextButton(
                    onPressed: _skipOnboarding,
                    child: const Text("I'll do this later"),
                  ),
          ),
        ],
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.s24),
          child: Align(
            alignment: Alignment.topCenter,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 800),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AppFeedbackBanner(
                    title: widget.requiredConnection
                        ? 'Connect your broker'
                        : 'Optional Broker Onboarding',
                    message: widget.requiredConnection
                        ? 'Verify a broker to start your strategy questionnaire, or go to your dashboard and connect later.'
                        : 'Choose a supported broker to sync your portfolio, or skip for now to explore your dashboard.',
                    variant: AppFeedbackVariant.info,
                  ),
                  const SizedBox(height: AppSpacing.s24),
                  AppCard(
                    header: AppSectionHeader(
                      title: 'Connect Your Broker',
                      subtitle: 'Choose from available brokers',
                      trailing: AppStatusBadge(
                        label: widget.requiredConnection
                            ? 'Required for trading'
                            : 'Optional',
                        variant: AppStatusVariant.neutral,
                        semanticsLabel: widget.requiredConnection
                            ? 'Broker connection status: Required'
                            : 'Broker connection status: Optional',
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        BrokerConnectionsSection(
                          brokerRepository: _brokerRepository,
                          requiredOnboarding: widget.requiredConnection,
                          onboardingSkipAction: widget.onSkipPaid == null
                              ? null
                              : AppButton(
                                  text: "I'll do this later",
                                  variant: AppButtonVariant.outlined,
                                  onPressed: _finishing
                                      ? null
                                      : _skipOnboarding,
                                  semanticsLabel: 'Skip broker onboarding and go to dashboard',
                                ),
                          authLauncher: widget.authLauncher,
                          onDashboard: _finishOnboarding,
                          onAccountConnected: (account) {
                            if (widget.requiredConnection &&
                                !account.isSimulated &&
                                ModalRoute.of(context)?.isCurrent == true) {
                              _finishOnboarding();
                            }
                          },
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.s24),
                  if (_finishError != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 14),
                      child: Text(
                        _finishError!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                  Wrap(
                    alignment: WrapAlignment.end,
                    spacing: AppSpacing.s16,
                    runSpacing: 12,
                    children: [
                      if (!widget.requiredConnection)
                        AppButton(
                          text: "I'll do this later",
                          variant: AppButtonVariant.outlined,
                          onPressed: _finishing ? null : _skipOnboarding,
                          semanticsLabel:
                              'Skip broker onboarding and go to dashboard',
                        ),
                      AppButton(
                        text: widget.requiredConnection
                            ? (_finishing
                                  ? 'Checking broker...'
                                  : 'Check connection and continue')
                            : 'Continue to Dashboard',
                        onPressed: _finishing ? null : _finishOnboarding,
                        semanticsLabel: widget.requiredConnection
                            ? 'Verify broker before strategy onboarding'
                            : 'Continue to Dashboard',
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
