import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../../core/network/api_client.dart';
import '../../../../core/network/api_exception.dart';
import 'manual_qr_screen.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../information/widgets/tenant_policy_links.dart';

/// Free onboarding and organization-configured paid-tier checkout.
class SubscriptionScreen extends StatefulWidget {
  const SubscriptionScreen({
    super.key,
    this.embedded = false,
    this.organizationName,
    this.organizationSlug,
    this.selectedTier,
    this.onSelectTier,
    this.onCheckout,
    this.apiClient,
    this.onHistory,
    this.onSignOut,
  });

  final bool embedded;
  final String? organizationName;
  final String? organizationSlug;
  final ApiClient? apiClient;
  final String? selectedTier;

  static String? tierLabel(String? tier) => switch (tier) {
    'FREE' => 'Free',
    'SILVER' => 'Silver',
    'GOLD' => 'Gold',
    'PLATINUM' => 'Platinum',
    _ => null,
  };
  static const planPrices = <String, int>{
    'SILVER': 500,
    'GOLD': 1000,
    'PLATINUM': 1500,
  };
  final Future<void> Function(String tier)? onSelectTier;
  final Future<Map<String, dynamic>> Function(String tier, bool create)?
  onCheckout;
  final Future<List<dynamic>> Function()? onHistory;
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
        if (widget.onCheckout == null) {
          setState(() {
            _error =
                'Payment setup pending. Your organization must configure its approved payment instructions.';
          });
          return;
        }
        final checkoutTheme = Theme.of(context);
        await Navigator.of(context).push<void>(
          MaterialPageRoute<void>(
            builder: (_) => Theme(
              data: checkoutTheme,
              child: HostedPaymentScreen(
                      organizationName: widget.organizationName,
                      organizationSlug: widget.organizationSlug,
                      tier: code,
                      amount: SubscriptionScreen.planPrices[code]!,
                      apiClient: widget.apiClient,
                      load: (create) => widget.onCheckout!(code, create),
                    ),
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
                    if (widget.organizationName?.isNotEmpty == true)
                      Text(
                        widget.organizationName!,
                        style: theme.textTheme.titleMedium,
                      ),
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
                          ? 'Free is the default choice${widget.organizationName?.isNotEmpty == true ? ' for ${widget.organizationName}' : ''}. Paid plans need your organization’s approved payment setup.'
                          : selectedName != null
                          ? 'Your current plan is saved. Upgrade through secure checkout.'
                          : 'Free includes no static IP or Strategies access. Paid tiers unlock Strategies and static IP eligibility after verified checkout.',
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
                    if (widget.onHistory != null) ...[
                      const SizedBox(height: AppSpacing.s12),
                      Align(
                        alignment: Alignment.centerLeft,
                        child: TextButton(
                          onPressed: () => Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => PaymentHistoryScreen(
                                load: widget.onHistory!,
                                apiClient: widget.apiClient,
                                slug: widget.organizationSlug,
                                organization: widget.organizationName,
                              ),
                            ),
                          ),
                          child: const Text('Payment history'),
                        ),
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
                : 'INR ${SubscriptionScreen.planPrices[name.toUpperCase()]}',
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
              text: name == 'Free' ? 'Choose Free' : 'Make payment',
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
/// Hosted checkout keeps all payment credentials on the provider's site.
/// The return to WiseInvestor is a status check, never a browser-side activation.
class HostedPaymentScreen extends StatefulWidget {
  const HostedPaymentScreen({
    super.key,
    required this.tier,
    required this.amount,
    required this.load,
    this.apiClient,
    this.organizationName,
    this.organizationSlug,
  });
  final String? organizationName;
  final ApiClient? apiClient;
  final String? organizationSlug;
  final String tier;
  final int amount;
  final Future<Map<String, dynamic>> Function(bool create) load;
  @override
  State<HostedPaymentScreen> createState() => _HostedPaymentScreenState();
}

class _HostedPaymentScreenState extends State<HostedPaymentScreen> {
  Map<String, dynamic>? _data;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh({bool create = false, bool finish = false}) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final data = await widget.load(create);
      if (!mounted) return;
      setState(() => _data = data);
      if (finish &&
          data['status'] == 'CAPTURED' &&
          data['current_tier'] == widget.tier) {
        Navigator.of(context).pop();
      }
    } catch (error) {
      if (mounted)
        setState(
          () => _error = error is ApiException
              ? error.message
              : 'Unable to check payment. Please try again.',
        );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _open() async {
    final uri = Uri.tryParse(_data?['checkout_url']?.toString() ?? '');
    if (uri == null ||
        uri.scheme != 'https' ||
        !{'rzp.io', 'razorpay.com', 'pay.razorpay.com'}.contains(uri.host) ||
        uri.userInfo.isNotEmpty ||
        (uri.hasPort && uri.port != 443)) {
      setState(() => _error = 'The secure payment link is unavailable.');
      return;
    }
    try {
      if (!await launchUrl(uri, mode: LaunchMode.externalApplication))
        throw StateError('Launch failed');
    } catch (_) {
      if (mounted)
        setState(() => _error = 'Could not open checkout. Try again.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    final mode = data?['mode'];
    if (mode == 'MANUAL_QR' ||
        data?['gateway'] == 'MANUAL_QR' &&
            {
              'PENDING',
              'EXPIRED',
              'REVIEW_REQUIRED',
              'LATE_REVIEW',
            }.contains(data?['status'])) {
      if (mode != 'MANUAL_QR' ||
          widget.apiClient == null ||
          widget.organizationSlug == null) {
        return Scaffold(
          appBar: AppBar(title: const Text('Payment')),
          body: const Center(
            child: Text(
              'QR checkout unavailable. If you already paid, contact support. Do not pay again.',
            ),
          ),
        );
      }
      return ManualQrScreen(
        client: widget.apiClient!,
        slug: widget.organizationSlug!,
        organization: widget.organizationName ?? widget.organizationSlug!,
        tier: widget.tier,
        initial: data!,
      );
    }
    final enabled = mode == 'RAZORPAY_TEST' || mode == 'RAZORPAY_LIVE';
    final status = data?['status'];
    final link = data?['checkout_url']?.toString() ?? '';
    final pending = status == 'PENDING' || status == 'REVIEW_REQUIRED';
    final price = (data?['prices'] as Map?)?[widget.tier] ?? widget.amount;
    return Scaffold(
      appBar: AppBar(title: const Text('Payment')),
      body: SingleChildScrollView(
        padding: AppSpacing.pagePadding,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 580),
            child: AppCard(
              header: const Text('Subscription payment'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (widget.organizationName?.isNotEmpty == true) ...[
                    Text(
                      widget.organizationName!,
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                  ],
                  Text(
                    '${SubscriptionScreen.tierLabel(widget.tier)} subscription',
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  Text(
                    'INR $price',
                    style: Theme.of(context).textTheme.headlineMedium,
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  if (mode == 'RAZORPAY_TEST')
                    const Text(
                      'Test gateway: no real money will be collected.',
                    ),
                  if (mode == 'RAZORPAY_LIVE')
                    const Text(
                      'Payment is collected by Razorpay. Available payment methods are shown on the secure payment page.',
                    ),
                  if (mode == 'DISABLED')
                    const Text(
                      'Payment setup pending. Your organization must configure its approved payment instructions.',
                    ),
                  if (status == 'PENDING')
                    const Text(
                      'Awaiting payment verification. Return here after completing payment and check status.',
                    ),
                  if (status == 'REVIEW_REQUIRED')
                    const Text(
                      'Payment setup needs reconciliation. Contact support before making another payment.',
                    ),
                  if (status == 'CAPTURED') const Text('Payment verified.'),
                  if (status == 'EXPIRED' || status == 'CANCELLED')
                    const Text(
                      'The previous checkout ended. You can create a new checkout.',
                    ),
                  if (data?['reference'] != null)
                    Text('Reference: ${data!['reference']}'),
                  if (_busy) const LinearProgressIndicator(),
                  if (_error != null)
                    Text(
                      _error!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  const SizedBox(height: AppSpacing.s16),
                  TenantPolicyLinks(
                    organizationSlug: widget.organizationSlug,
                    includeRefund: true,
                  ),
                  if (enabled && !pending && status != 'CAPTURED')
                    AppButton(
                      text: 'Create secure checkout',
                      onPressed: _busy ? null : () => _refresh(create: true),
                      isFullWidth: true,
                    ),
                  if (enabled && status == 'PENDING' && link.isNotEmpty)
                    AppButton(
                      text: 'Continue to secure payment',
                      onPressed: _busy ? null : _open,
                      isFullWidth: true,
                    ),
                  TextButton(
                    onPressed: _busy ? null : () => _refresh(finish: true),
                    child: Text(
                      status == 'CAPTURED'
                          ? 'Continue'
                          : 'Check payment status',
                    ),
                  ),
                  TextButton(
                    onPressed: _busy ? null : () => Navigator.of(context).pop(),
                    child: const Text('Back to plans'),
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

class PaymentHistoryScreen extends StatefulWidget {
  const PaymentHistoryScreen({
    super.key,
    required this.load,
    this.apiClient,
    this.slug,
    this.organization,
  });
  final ApiClient? apiClient;
  final String? slug, organization;
  final Future<List<dynamic>> Function() load;

  @override
  State<PaymentHistoryScreen> createState() => _PaymentHistoryScreenState();
}

class _PaymentHistoryScreenState extends State<PaymentHistoryScreen> {
  late Future<List<dynamic>> _history = widget.load();

  @override
  void didUpdateWidget(covariant PaymentHistoryScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.slug != widget.slug ||
        oldWidget.apiClient != widget.apiClient) {
      _history = widget.load();
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Payment history')),
    body: FutureBuilder<List<dynamic>>(
      future: _history,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done)
          return const Center(child: CircularProgressIndicator());
        if (snapshot.hasError)
          return const Center(child: Text('Unable to load payment history.'));
        final rows = snapshot.data ?? [];
        if (rows.isEmpty)
          return const Center(child: Text('No payments recorded.'));
        return ListView.builder(
          padding: AppSpacing.pagePadding,
          itemCount: rows.length,
          itemBuilder: (context, index) {
            final row = rows[index] as Map;
            return Card(
              child: ListTile(
                onTap:
                    row['gateway'] == 'MANUAL_QR' &&
                        widget.apiClient != null &&
                        widget.slug != null
                    ? () async {
                        await Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => ManualQrScreen(
                              client: widget.apiClient!,
                              slug: widget.slug!,
                              organization: widget.organization ?? widget.slug!,
                              tier: row['tier'],
                              initial: Map<String, dynamic>.from(row),
                            ),
                          ),
                        );
                        if (mounted) {
                          final refreshed = widget.load();
                          setState(() {
                            _history = refreshed;
                          });
                        }
                      }
                    : null,
                trailing: row['gateway'] == 'MANUAL_QR'
                    ? const Icon(Icons.chevron_right)
                    : null,
                title: Text(
                  '${SubscriptionScreen.tierLabel(row['tier']?.toString()) ?? row['tier']} • ${row['currency']} ${row['amount']}',
                ),
                subtitle: Text(
                  '${row['gateway'] ?? 'DEMO'} | ${row['status']}\n${row['reference']}',
                ),
              ),
            );
          },
        );
      },
    ),
  );
}
