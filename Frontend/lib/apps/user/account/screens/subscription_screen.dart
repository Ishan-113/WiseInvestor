import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_exception.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';

/// A display-only preview unless used as the plan selection step of signup.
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
      await widget.onSelectTier!(tier.toUpperCase());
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
                      isLoading: _submittingTier == name,
                      onSelect:
                          isSignup &&
                              _submittingTier == null &&
                              name != selectedName
                          ? () => _select(name)
                          : null,
                      accent: theme.brightness == Brightness.dark
                          ? dark
                          : light,
                    ),
                ];
                final wide = constraints.maxWidth >= 900;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      isSignup
                          ? (selectedName == 'Free'
                                ? 'Upgrade your subscription'
                                : 'Choose your subscription')
                          : 'Subscription plans',
                      style: theme.textTheme.headlineSmall,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    Text(
                      isSignup
                          ? 'Select a tier to finish signing up${widget.organizationName?.isNotEmpty == true ? ' for ${widget.organizationName}' : ''}. No payment will be collected.'
                          : selectedName != null
                          ? 'Your choice is saved. Pricing and billing are not active.'
                          : 'Free includes no static IP. Silver, Gold and Platinum include IP eligibility. Pricing and billing are not active.',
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
                    if (wide)
                      IntrinsicHeight(
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            for (var i = 0; i < cards.length; i++) ...[
                              if (i > 0) const SizedBox(width: AppSpacing.s16),
                              Expanded(child: cards[i]),
                            ],
                          ],
                        ),
                      )
                    else
                      for (var i = 0; i < cards.length; i++) ...[
                        if (i > 0) const SizedBox(height: AppSpacing.s16),
                        cards[i],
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
    required this.isLoading,
    this.onSelect,
  });

  final String name;
  final Color accent;
  final bool selectionMode;
  final bool isSelected;
  final bool isLoading;
  final VoidCallback? onSelect;

  static const _features = [
    'Portfolio dashboard',
    'Research and recommendations',
    'Strategy insights',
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
            name == 'Free' ? 'Free plan' : 'Pricing to be announced',
            style: theme.textTheme.titleSmall,
          ),
          const SizedBox(height: AppSpacing.s12),
          for (final feature in _features)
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
          const SizedBox(height: AppSpacing.s12),
          if (selectionMode && !isSelected)
            AppButton(
              text: 'Choose $name',
              onPressed: onSelect,
              isLoading: isLoading,
              isFullWidth: true,
            )
          else
            AppStatusBadge(
              label: isSelected ? 'Selected' : 'Coming Soon',
              variant: isSelected
                  ? AppStatusVariant.success
                  : AppStatusVariant.neutral,
            ),
        ],
      ),
    );
  }
}
