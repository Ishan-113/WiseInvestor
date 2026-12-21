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

/// Optional broker onboarding screen presented after successful authentication
/// before reaching the User Dashboard.
///
/// Offers optional connection to supported brokers (starting with Zerodha Kite
/// Connect) or skipping ("I'll do this later"), ensuring users can explore
/// WiseInvestor without connecting a broker.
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
  });

  final AuthService authService;
  final String environmentLabel;
  final VoidCallback onOnboardingFinished;
  final ApiClient? apiClient;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final OrganizationContextController? organizationContext;

  @override
  State<BrokerOnboardingScreen> createState() => _BrokerOnboardingScreenState();
}

class _BrokerOnboardingScreenState extends State<BrokerOnboardingScreen> {
  late BrokerConnectionRepository _brokerRepository;
  bool _ownsBrokerRepository = false;
  int? _lastOrganizationId;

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
      _lastOrganizationId = widget.organizationContext?.selectedOrganization?.id;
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

  Future<void> _skipOnboarding() async {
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
    return Scaffold(
      appBar: AppBar(
        title: const Text('Broker Onboarding'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: AppSpacing.s16),
            child: TextButton(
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
                  const AppFeedbackBanner(
                    title: 'Optional Broker Onboarding',
                    message: 'Connect a supported broker like Zerodha Kite Connect to sync holdings and execute recommendations, or skip for now to explore WiseInvestor.',
                    variant: AppFeedbackVariant.info,
                  ),
                  const SizedBox(height: AppSpacing.s24),
                  AppCard(
                    header: const AppSectionHeader(
                      title: 'Connect Your Broker',
                      subtitle: 'Backend-mediated OAuth integration (Optional)',
                      trailing: AppStatusBadge(
                        label: 'Optional',
                        variant: AppStatusVariant.neutral,
                        semanticsLabel: 'Broker connection status: Optional',
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        BrokerConnectionsSection(
                          brokerRepository: _brokerRepository,
                          authLauncher: widget.authLauncher,
                          onDashboard: _skipOnboarding,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.s24),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      AppButton(
                        text: "I'll do this later",
                        variant: AppButtonVariant.outlined,
                        onPressed: _skipOnboarding,
                        semanticsLabel:
                            'Skip broker onboarding and go to dashboard',
                      ),
                      const SizedBox(width: AppSpacing.s16),
                      AppButton(
                        text: 'Continue to Dashboard',
                        onPressed: _skipOnboarding,
                        semanticsLabel: 'Continue to WiseInvestor Dashboard',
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
