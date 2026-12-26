import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../../core/network/api_exception.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../information/widgets/tenant_policy_links.dart';

/// Free onboarding and explicit, simulated paid-tier checkout.
class SubscriptionScreen extends StatefulWidget {
  const SubscriptionScreen({
    super.key,
    this.embedded = false,
    this.organizationName,
    this.organizationSlug,
    this.selectedTier,
    this.onSelectTier,
    this.onCheckout,
    this.onHistory,
    this.onSignOut,
  });

  final bool embedded;
  final String? organizationName;
  final String? organizationSlug;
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
        final checkoutTheme = Theme.of(context);
        await Navigator.of(context).push<void>(
          MaterialPageRoute<void>(
            builder: (_) => Theme(
              data: checkoutTheme,
              child: widget.onCheckout == null
                  ? DemoPaymentScreen(
                      organizationName: widget.organizationName,
                      organizationSlug: widget.organizationSlug,
                      tier: tier,
                      amount: SubscriptionScreen.demoPrices[code]!,
                      onConfirm: () => widget.onSelectTier!(code),
                    )
                  : HostedPaymentScreen(
                      organizationName: widget.organizationName,
                      organizationSlug: widget.organizationSlug,
                      tier: code,
                      amount: SubscriptionScreen.demoPrices[code]!,
                      load: (create) => widget.onCheckout!(code, create),
                      onDemo: () => widget.onSelectTier!(code),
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
                          ? 'Free is the default choice${widget.organizationName?.isNotEmpty == true ? ' for ${widget.organizationName}' : ''}. Paid tiers require verified checkout. Local demo mode does not collect money.'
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
                              builder: (_) =>
                                  PaymentHistoryScreen(load: widget.onHistory!),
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
class DemoPaymentScreen extends StatefulWidget {
  const DemoPaymentScreen({
    super.key,
    required this.tier,
    required this.amount,
    required this.onConfirm,
    this.organizationName,
    this.organizationSlug,
  });

  final String? organizationName;
  final String? organizationSlug;

  final String tier;
  final int amount;
  final Future<void> Function() onConfirm;

  @override
  State<DemoPaymentScreen> createState() => _DemoPaymentScreenState();
}

class _DemoPaymentScreenState extends State<DemoPaymentScreen> {
  bool _opening = false;

  Future<void> _openGateway() async {
    if (_opening) return;
    setState(() => _opening = true);
    final theme = Theme.of(context);
    final completed = await Navigator.of(context).push<bool>(
      MaterialPageRoute<bool>(
        builder: (_) => Theme(
          data: theme,
          child: DemoGatewayScreen(
            organizationName: widget.organizationName,
            tier: widget.tier,
            amount: widget.amount,
            onConfirm: widget.onConfirm,
          ),
        ),
      ),
    );
    if (!mounted) return;
    setState(() => _opening = false);
    if (completed == true) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Payment')),
      body: SingleChildScrollView(
        padding: AppSpacing.pagePadding,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 580),
            child: AppCard(
              header: const Text('Payment summary'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (widget.organizationName?.isNotEmpty == true) ...[
                    Text(
                      widget.organizationName!,
                      style: theme.textTheme.titleLarge,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                  ],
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
                    'Test checkout. Continue to the demo payment gateway to choose a payment method. No real charge.',
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  TenantPolicyLinks(
                    organizationSlug: widget.organizationSlug,
                    includeRefund: true,
                  ),
                  AppButton(
                    text: 'Demo payment',
                    onPressed: _opening ? null : _openGateway,
                    isFullWidth: true,
                  ),
                  TextButton(
                    onPressed: _opening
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
    );
  }
}

/// A separate simulated gateway, not a clone of a real provider. It never asks
/// for payment credentials. Only the final confirmation invokes the demo API.
class DemoGatewayScreen extends StatefulWidget {
  const DemoGatewayScreen({
    super.key,
    required this.tier,
    required this.amount,
    required this.onConfirm,
    this.organizationName,
  });

  final String tier;
  final int amount;
  final String? organizationName;
  final Future<void> Function() onConfirm;

  @override
  State<DemoGatewayScreen> createState() => _DemoGatewayScreenState();
}

class _DemoGatewayScreenState extends State<DemoGatewayScreen> {
  String? _method;
  bool _showDetails = false;
  bool _sampleFilled = false;
  bool _submitting = false;
  String? _error;

  Future<void> _confirm() async {
    if (_submitting || _method == null || !_showDetails || !_sampleFilled)
      return;
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await widget.onConfirm();
      if (!mounted) return;
      setState(() => _submitting = false);
      Navigator.of(context).pop(true);
    } catch (error) {
      if (mounted)
        setState(() {
          _submitting = false;
          _error = error is ApiException
              ? error.message
              : 'Could not record demo payment. Please try again.';
        });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return PopScope(
      canPop: !_submitting,
      child: Scaffold(
        appBar: AppBar(title: const Text('Demo payment gateway')),
        body: SingleChildScrollView(
          padding: AppSpacing.pagePadding,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 620),
              child: AppCard(
                header: Row(
                  children: [
                    Icon(Icons.lock_outline, color: theme.colorScheme.primary),
                    const SizedBox(width: AppSpacing.s8),
                    Expanded(
                      child: Text(
                        widget.organizationName ?? 'Subscription checkout',
                        style: theme.textTheme.titleLarge,
                      ),
                    ),
                    const AppStatusBadge(
                      label: 'DEMO ONLY',
                      variant: AppStatusVariant.warning,
                    ),
                  ],
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      '${widget.tier} subscription',
                      style: theme.textTheme.titleMedium,
                    ),
                    Text(
                      'INR ${widget.amount}',
                      style: theme.textTheme.headlineMedium,
                    ),
                    const SizedBox(height: AppSpacing.s12),
                    if (!_showDetails) ...[
                      Text(
                        'Choose payment method',
                        style: theme.textTheme.titleMedium,
                      ),
                      const SizedBox(height: AppSpacing.s8),
                      Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s8,
                        children: [
                          for (final (method, icon) in const [
                            ('UPI', Icons.qr_code_rounded),
                            ('Card', Icons.credit_card_rounded),
                            ('Net banking', Icons.account_balance_outlined),
                          ])
                            ChoiceChip(
                              avatar: Icon(icon),
                              label: Text(method),
                              selected: _method == method,
                              onSelected: (selected) => setState(() {
                                _method = selected ? method : null;
                                _sampleFilled = false;
                              }),
                            ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.s12),
                      const Text(
                        'Select a simulated payment method to continue.',
                      ),
                    ] else ...[
                      Text(
                        '$_method payment details',
                        style: theme.textTheme.titleLarge,
                      ),
                      const SizedBox(height: AppSpacing.s8),
                      const Text(
                        'Use the supplied sample details only. This form does not accept or send real payment credentials.',
                      ),
                      const SizedBox(height: AppSpacing.s12),
                      for (final (label, sample) in switch (_method) {
                        'UPI' => const [('UPI ID', 'demo-user@sample.invalid')],
                        'Card' => const [
                          ('Cardholder name', 'Demo Cardholder'),
                          ('Card number', 'XXXX XXXX XXXX 4242'),
                          ('Expiry date', '12/30'),
                          ('CVV', 'XXX'),
                        ],
                        'Net banking' => const [
                          ('Bank', 'Demo Bank'),
                          ('Customer ID', 'DEMO-USER'),
                          ('Authorization', 'Simulated approval'),
                        ],
                        _ => const <(String, String)>[],
                      }) ...[
                        InputDecorator(
                          decoration: InputDecoration(
                            labelText: label,
                            floatingLabelBehavior: FloatingLabelBehavior.always,
                            border: const OutlineInputBorder(),
                            prefixIcon: const Icon(
                              Icons.lock_outline,
                              size: 18,
                            ),
                          ),
                          child: Text(_sampleFilled ? sample : 'Sample only'),
                        ),
                        const SizedBox(height: AppSpacing.s8),
                      ],
                      if (!_sampleFilled)
                        AppButton(
                          text: 'Use sample details',
                          variant: AppButtonVariant.outlined,
                          onPressed: () => setState(() => _sampleFilled = true),
                          isFullWidth: true,
                        )
                      else
                        const AppStatusBadge(
                          label: 'Sample details ready',
                          variant: AppStatusVariant.success,
                        ),
                      TextButton(
                        onPressed: _submitting
                            ? null
                            : () => setState(() {
                                _showDetails = false;
                                _sampleFilled = false;
                                _error = null;
                              }),
                        child: const Text('Change payment method'),
                      ),
                    ],
                    const SizedBox(height: AppSpacing.s8),
                    const Text(
                      'No money will be collected. Only a demo receipt will be saved.',
                    ),
                    if (_error != null) ...[
                      const SizedBox(height: AppSpacing.s8),
                      Text(
                        _error!,
                        style: TextStyle(color: theme.colorScheme.error),
                      ),
                    ],
                    const SizedBox(height: AppSpacing.s16),
                    AppButton(
                      text: _showDetails
                          ? 'Complete demo payment'
                          : 'Continue to payment details',
                      onPressed:
                          _submitting ||
                              _method == null ||
                              (_showDetails && !_sampleFilled)
                          ? null
                          : _showDetails
                          ? _confirm
                          : () => setState(() => _showDetails = true),
                      isLoading: _submitting,
                      isFullWidth: true,
                    ),
                    TextButton(
                      onPressed: _submitting
                          ? null
                          : () => Navigator.of(context).pop(false),
                      child: const Text('Cancel payment'),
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

/// Hosted checkout keeps all payment credentials on the provider's site.
/// The return to WiseInvestor is a status check, never a browser-side activation.
class HostedPaymentScreen extends StatefulWidget {
  const HostedPaymentScreen({
    super.key,
    required this.tier,
    required this.amount,
    required this.load,
    required this.onDemo,
    this.organizationName,
    this.organizationSlug,
  });
  final String? organizationName;
  final String? organizationSlug;
  final String tier;
  final int amount;
  final Future<Map<String, dynamic>> Function(bool create) load;
  final Future<void> Function() onDemo;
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
    if (mode == 'DEMO') {
      return DemoPaymentScreen(
        organizationName: widget.organizationName,
        tier: SubscriptionScreen.tierLabel(widget.tier)!,
        amount: widget.amount,
        onConfirm: widget.onDemo,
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
                      'Payments are not activated yet. The administrator must finish payment gateway setup.',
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

class PaymentHistoryScreen extends StatelessWidget {
  const PaymentHistoryScreen({super.key, required this.load});
  final Future<List<dynamic>> Function() load;
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Payment history')),
    body: FutureBuilder<List<dynamic>>(
      future: load(),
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
