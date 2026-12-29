import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../screens/broker_onboarding_screen.dart';
import 'broker_boundary.dart';
import 'signup_plan_gate.dart';

/// A broker is required for paid strategy onboarding, not dashboard access.
/// Deferring setup is a local UX preference, never a backend entitlement.
class BrokerOnboardingGate extends StatefulWidget {
  const BrokerOnboardingGate({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.builder,
    this.apiClient,
    this.brokerRepository,
    this.organizationContext,
    this.onSignOut,
  });

  final AuthService authService;
  final String environmentLabel;
  final WidgetBuilder builder;
  final ApiClient? apiClient;
  final BrokerConnectionRepository? brokerRepository;
  final OrganizationContextController? organizationContext;
  final Future<void> Function()? onSignOut;

  @override
  State<BrokerOnboardingGate> createState() => _BrokerOnboardingGateState();
}

class _BrokerOnboardingGateState extends State<BrokerOnboardingGate> {
  String? _loadedKey;
  Future<bool>? _deferred;
  final _localDeferred = <String>{};

  String? _scopeKey(Map<String, dynamic>? membership) {
    final accountId = widget.authService.session.user?['id'];
    final orgId = membership?['organization_id'];
    if (accountId is! int || accountId <= 0 || orgId is! int || orgId <= 0) {
      return null;
    }
    return 'paid_broker_onboarding_deferred_v1_$accountId:$orgId';
  }

  bool _current(int generation, Object? slug, String? key) {
    final currentMembership = activeSignupMembership(
      widget.authService,
      widget.organizationContext,
    );
    return mounted &&
        widget.authService.isAuthenticated &&
        widget.authService.sessionGeneration == generation &&
        currentMembership?['organization_slug'] == slug &&
        _scopeKey(currentMembership) == key;
  }

  Future<bool> _readDeferred(String key) async {
    if (_localDeferred.contains(key)) return true;
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getBool(key) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<void> _deferPaid(String key, int generation, Object? slug) async {
    if (!_current(generation, slug, key)) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!_current(generation, slug, key)) return;
      await prefs.setBool(key, true);
    } catch (_) {
      // Still allow deferring for this session if local storage is unavailable.
    }
    if (!_current(generation, slug, key)) return;
    setState(() {
      _localDeferred.add(key);
      _deferred = Future.value(true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final authService = widget.authService;
    final organizationContext = widget.organizationContext;
    return ListenableBuilder(
      listenable: Listenable.merge([authService, organizationContext]),
      builder: (context, _) {
        final membership = activeSignupMembership(
          authService,
          organizationContext,
        );
        final paidTier = const {
          'SILVER',
          'GOLD',
          'PLATINUM',
        }.contains(membership?['signup_plan_tier']);
        final requiredBroker =
            paidTier &&
            membership?['strategy_onboarding_required'] == true &&
            membership?['strategy_broker_required'] == true;
        if (!requiredBroker &&
            (paidTier || !authService.session.needsOnboarding)) {
          return widget.builder(context);
        }
        final slug = membership?['organization_slug'];
        final generation = authService.sessionGeneration;
        final key = requiredBroker ? _scopeKey(membership) : null;
        Widget setup() => BrokerOnboardingScreen(
          key: ValueKey('broker-setup-$generation-$slug'),
          authService: authService,
          environmentLabel: widget.environmentLabel,
          apiClient: widget.apiClient,
          brokerRepository: widget.brokerRepository,
          organizationContext: organizationContext,
          requiredConnection: requiredBroker,
          onSignOut: widget.onSignOut,
          onDeferPaid: key == null
              ? null
              : () => _deferPaid(key, generation, slug),
          onOnboardingFinished: () {
            if (requiredBroker) {
              if (!_current(generation, slug, key)) return;
              final session = authService.session;
              final profile = session.user!;
              authService.updateSession(
                session.copyWith(
                  user: {
                    ...profile,
                    'organizations': [
                      for (final row in profile['organizations'] as List)
                        if (row is Map<String, dynamic> &&
                            row['organization_slug'] == slug)
                          {...row, 'strategy_broker_required': false}
                        else
                          row,
                    ],
                  },
                ),
              );
            }
            authService.completeOnboarding();
          },
        );
        if (!requiredBroker || key == null) return setup();
        if (_loadedKey != key || _deferred == null) {
          _loadedKey = key;
          _deferred = _readDeferred(key);
        }
        return FutureBuilder<bool>(
          key: ValueKey(key),
          future: _deferred,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const Scaffold(
                body: Center(child: CircularProgressIndicator()),
              );
            }
            return snapshot.data == true ? widget.builder(context) : setup();
          },
        );
      },
    );
  }
}
