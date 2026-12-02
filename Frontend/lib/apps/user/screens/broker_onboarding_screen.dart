import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../shared/components/components.dart';
import '../../../shared/themes/app_spacing.dart';
import '../account/data/broker_repository.dart';
import '../account/widgets/broker_connections_section.dart';
import '../shared/broker_boundary.dart';

/// Optional broker onboarding screen presented after successful authentication
/// before reaching the User Dashboard.
///
/// Offers optional connection to Zerodha or skipping ("I'll do this later"),
/// ensuring users can explore the app without connecting a broker.
class BrokerOnboardingScreen extends StatefulWidget {
  const BrokerOnboardingScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.onOnboardingFinished,
    this.brokerRepository,
  });

  final AuthService authService;
  final String environmentLabel;
  final VoidCallback onOnboardingFinished;
  final BrokerConnectionRepository? brokerRepository;

  @override
  State<BrokerOnboardingScreen> createState() => _BrokerOnboardingScreenState();
}

class _BrokerOnboardingScreenState extends State<BrokerOnboardingScreen> {
  late BrokerConnectionRepository _brokerRepository;
  bool _ownsBrokerRepository = false;

  @override
  void initState() {
    super.initState();
    if (widget.brokerRepository != null) {
      _brokerRepository = widget.brokerRepository!;
      _ownsBrokerRepository = false;
    } else {
      _brokerRepository = MockBrokerRepository(clock: () => DateTime.now());
      _ownsBrokerRepository = true;
    }
  }

  @override
  void dispose() {
    if (_ownsBrokerRepository) {
      _brokerRepository.dispose();
    }
    super.dispose();
  }

  Future<void> _skipOnboarding() async {
    final userEmail = widget.authService.session.user?['email']?.toString() ??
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
                    message: 'Connect a supported broker like Zerodha to enable live portfolio sync and order execution, or skip for now to explore WiseInvestor.',
                    variant: AppFeedbackVariant.info,
                  ),
                  const SizedBox(height: AppSpacing.s24),
                  AppCard(
                    header: const AppSectionHeader(
                      title: 'Connect Your Broker',
                      subtitle: 'Secure OAuth / API integration (Optional)',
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
                          onAccountConnected: (_) {},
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
                        semanticsLabel: 'Skip broker onboarding and go to dashboard',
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
