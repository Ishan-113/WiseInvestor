import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_exception.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';

/// Free onboarding and explicit, simulated paid-tier checkout.
class SubscriptionScreen extends StatefulWidget {
  const SubscriptionScreen({
    super.key,
    this.embedded = false,
    this.organizationName,
    this.selectedTier,
    this.onSelectTier,
    this.onSignOut,
  });

  final bool embedded;
  final String? organizationName;
  final String? selectedTier;

  static String? tierLabel(String? tier) => switch (tier) {
    'FREE' => 'Free',
    'SILVER' => 'Silver',
    'GOLD' => 'Gold',
    'PLATINUM' => 'Platinum',
    _ => null,
  };
  static const demoPrices = <String, int>{
    'SILVER': 500,
    'GOLD': 1000,
    'PLATINUM': 1500,
  };
  final Future<void> Function(String tier)? onSelectTier;
  final VoidCallback? onSignOut;

  @override
  State<SubscriptionScreen> createState() => _SubscriptionScreenState();
}

class _SubscriptionScreenState extends State<SubscriptionScreen> {
  String? _submittingTier;
  String? _error;

  Future<void> _select(String tier) async {
    if (_submittingTier != null) return;
    setState(() {
      _submittingTier = tier;
      _error = null;
    });
    try {
      final code = tier.toUpperCase();
      if (code == 'FREE') {
        await widget.onSelectTier!(code);
      } else {
        await Navigator.of(context).push<void>(
          MaterialPageRoute<void>(
            builder: (_) => DemoPaymentScreen(
              tier: tier,
              amount: SubscriptionScreen.demoPrices[code]!,
              onConfirm: () => widget.onSelectTier!(code),
            ),
          ),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error is ApiException
              ? error.message
              : 'Could not save your plan. Please try again.';
        });
      }
    } finally {
      if (mounted) setState(() => _submittingTier = null);
    }
  }

  static const _tiers = <(String, Color, Color)>[
    ('Free', Color(0xFF52675F), Color(0xFFB0C8BD)),
    ('Silver', Color(0xFF627083), Color(0xFFBAC6D6)),
    ('Gold', Color(0xFF8E5F12), Color(0xFFF2CE7E)),
    ('Platinum', Color(0xFF336B6E), Color(0xFFA2DFDB)),
  ];

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    final isSignup = widget.onSelectTier != null;
    final selectedName = SubscriptionScreen.tierLabel(widget.selectedTier);

    return Scaffold(
      appBar: widget.embedded
          ? null
          : AppBar(
              automaticallyImplyLeading: !isSignup || selectedName != null,
              title: const Text('Subscription'),
              actions: [
                if (widget.onSignOut != null)
                  TextButton(
                    onPressed: widget.onSignOut,
                    child: const Text('Sign out'),
                  ),
              ],
            ),
      body: SingleChildScrollView(
        padding: AppSpacing.pagePadding,
        child: Center(
          child: ConstrainedBox(
            constraints: BoxConstraints(
              maxWidth: widget.embedded ? double.infinity : 1040,
            ),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final cards = [
                  for (final (name, light, dark) in _tiers)
                    _PlanCard(
                      key: ValueKey('subscription-$name'),
                      name: name,
                      selectionMode: isSignup,
                      isSelected: name == selectedName,
                      isUpgrade:
                          selectedName != null &&
                          _tiers.indexWhere((tier) => tier.$1 == name) >
                              _tiers.indexWhere(
                                (tier) => tier.$1 == selectedName,
                              ),
                      isDefault:
                          isSignup && selectedName == null && name == 'Free',
                      isLoading: _submittingTier == name,
                      onSelect:
                          isSignup &&
                              _submittingTier == null &&
                              (selectedName == null ||
                                  _tiers.indexWhere((tier) => tier.$1 == name) >
                                      _tiers.indexWhere(
                                        (tier) => tier.$1 == selectedName,
                                      ))
                          ? () => _select(name)
                          : null,
                      accent: theme.brightness == Brightness.dark
                          ? dark
                          : light,
                    ),
                ];
                final columns = constraints.maxWidth >= 960
                    ? 4
                    : constraints.maxWidth >= 560
                    ? 2
                    : 1;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      isSignup
                          ? (selectedName != null
                                ? 'Upgrade your subscription'
                                : 'Choose your subscription')
                          : 'Subscription plans',
                      style: theme.textTheme.headlineSmall,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    Text(
                      isSignup
                          ? 'Free is the default choice${widget.organizationName?.isNotEmpty == true ? ' for ${widget.organizationName}' : ''}. Paid tiers use local demo checkout. No real payment will be collected.'
                          : selectedName != null
                          ? 'Your choice is saved. Paid-tier checkout is a simulation in local development; actual billing is not active.'
                          : 'Free includes no static IP or Strategies access. Silver, Gold and Platinum unlock Strategies and static IP eligibility after local demo confirmation. Actual billing is not active.',
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    if (selectedName != null) ...[
                      const SizedBox(height: AppSpacing.s12),
                      Text(
                        'Your selected tier: $selectedName',
                        style: theme.textTheme.titleMedium,
                      ),
                    ],
                    const SizedBox(height: AppSpacing.s24),
                    if (_error != null) ...[
                      Text(
                        _error!,
                        style: TextStyle(color: theme.colorScheme.error),
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ],
                    for (
                      var start = 0;
                      start < cards.length;
                      start += columns
                    ) ...[
                      if (start > 0) const SizedBox(height: AppSpacing.s16),
                      if (columns == 1)
                        cards[start]
                      else
                        IntrinsicHeight(
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              for (
                                var offset = 0;
                                offset < columns;
                                offset++
                              ) ...[
                                if (offset > 0)
                                  const SizedBox(width: AppSpacing.s16),
                                Expanded(child: cards[start + offset]),
                              ],
                            ],
                          ),
                        ),
                    ],
                  ],
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}

class _PlanCard extends StatelessWidget {
  const _PlanCard({
    super.key,
    required this.name,
    required this.accent,
    required this.selectionMode,
    required this.isSelected,
    required this.isUpgrade,
    required this.isDefault,
    required this.isLoading,
    this.onSelect,
  });

  final String name;
  final Color accent;
  final bool selectionMode;
  final bool isSelected;
  final bool isUpgrade;
  final bool isDefault;
  final bool isLoading;
  final VoidCallback? onSelect;

  static const _features = [
    'Portfolio dashboard',
    'Research and recommendations',
  ];

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final surface = Color.alphaBlend(
      accent.withValues(
        alpha: theme.brightness == Brightness.dark ? 0.20 : 0.13,
      ),
      theme.colorScheme.surface,
    );
    return AppCard(
      backgroundColor: surface,
      borderColor: Color.alphaBlend(
        accent.withValues(alpha: 0.55),
        theme.colorScheme.outlineVariant,
      ),
      header: Container(
        padding: const EdgeInsets.all(AppSpacing.s12),
        decoration: BoxDecoration(
          color: accent.withValues(alpha: 0.14),
          borderRadius: AppRadius.mediumAll,
        ),
        child: Row(
          children: [
            Icon(Icons.workspace_premium_outlined, color: accent),
            const SizedBox(width: AppSpacing.s8),
            Expanded(
              child: Text(
                name,
                style: theme.textTheme.titleLarge?.copyWith(color: accent),
              ),
            ),
          ],
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            name == 'Free'
                ? 'Free plan'
                : 'INR ${SubscriptionScreen.demoPrices[name.toUpperCase()]}',
            style: theme.textTheme.headlineMedium?.copyWith(
              fontWeight: FontWeight.w700,
              color: theme.colorScheme.onSurface,
            ),
          ),
          if (isDefault)
            const AppStatusBadge(
              label: 'Default choice',
              variant: AppStatusVariant.success,
            ),
          const SizedBox(height: AppSpacing.s12),
          if (selectionMode &&
              !isSelected &&
              (isUpgrade || onSelect != null || isLoading))
            AppButton(
              text: isUpgrade ? 'Upgrade' : 'Choose $name',
              onPressed: onSelect,
              isLoading: isLoading,
              isFullWidth: true,
            )
          else if (isSelected || isUpgrade || (!selectionMode && isDefault))
            AppStatusBadge(
              label: isSelected ? 'Selected' : 'Upgrade',
              variant: isSelected
                  ? AppStatusVariant.success
                  : AppStatusVariant.neutral,
            ),
          const SizedBox(height: AppSpacing.s16),
          const AppDivider(),
          const SizedBox(height: AppSpacing.s12),
          for (final feature in [
            ..._features,
            if (name != 'Free') 'Strategy insights',
          ])
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.s8),
              child: Row(
                children: [
                  Icon(Icons.check_rounded, color: accent, size: 18),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(child: Text(feature)),
                ],
              ),
            ),
          Text(
            name == 'Free' ? 'No static IP included' : 'Static IP eligibility',
            style: theme.textTheme.bodySmall,
          ),
          if (name == 'Free')
            const Text('Strategies and Signals require an upgrade'),
          const SizedBox(height: AppSpacing.s12),
        ],
      ),
    );
  }
}

/// Explicit demo checkout. The backend owns the price and checks that the
/// local-only demo is enabled; no account/payment instrument is collected.
class DemoPaymentScreen extends StatefulWidget {
  const DemoPaymentScreen({
    super.key,
    required this.tier,
    required this.amount,
    required this.onConfirm,
  });

  final String tier;
  final int amount;
  final Future<void> Function() onConfirm;

  @override
  State<DemoPaymentScreen> createState() => _DemoPaymentScreenState();
}

class _DemoPaymentScreenState extends State<DemoPaymentScreen> {
  bool _submitting = false;
  String? _error;

  Future<void> _confirm() async {
    if (_submitting) return;
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await widget.onConfirm();
      if (!mounted) return;
      setState(() => _submitting = false);
      Navigator.of(context).pop();
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error is ApiException
              ? error.message
              : 'Could not record demo payment. Please try again.';
          _submitting = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return PopScope(
      canPop: !_submitting,
      child: Scaffold(
        appBar: AppBar(title: const Text('Demo payment')),
        body: SingleChildScrollView(
          padding: AppSpacing.pagePadding,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 580),
              child: AppCard(
                header: const Text('Simulated checkout — no real charge'),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const AppStatusBadge(
                      label: 'DEMO ONLY',
                      variant: AppStatusVariant.warning,
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    Text(
                      '${widget.tier} subscription',
                      style: theme.textTheme.headlineSmall,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    Text(
                      'INR ${widget.amount}',
                      style: theme.textTheme.headlineMedium,
                    ),
                    const SizedBox(height: AppSpacing.s12),
                    const Text(
                      'This local development checkout does not request card, UPI, bank or payment credentials. No money will be collected. Confirming saves your demo payment and unlocks the selected tier.',
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    if (_error != null) ...[
                      Text(
                        _error!,
                        style: TextStyle(color: theme.colorScheme.error),
                      ),
                      const SizedBox(height: AppSpacing.s12),
                    ],
                    AppButton(
                      text: 'Complete demo payment',
                      onPressed: _submitting ? null : _confirm,
                      isLoading: _submitting,
                      isFullWidth: true,
                    ),
                    TextButton(
                      onPressed: _submitting
                          ? null
                          : () => Navigator.of(context).pop(),
                      child: const Text('Cancel and choose another plan'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
