import 'package:material_ui/material_ui.dart';

import 'user_landing_screen.dart';

class OrganizationLandingScreen extends StatefulWidget {
  const OrganizationLandingScreen({super.key, required this.submit});
  final Future<void> Function(Map<String, String> details) submit;

  @override
  State<OrganizationLandingScreen> createState() =>
      _OrganizationLandingScreenState();
}

class _OrganizationLandingScreenState extends State<OrganizationLandingScreen> {
  final _form = GlobalKey<FormState>();
  final _enquiry = GlobalKey();
  final _fields = <String, TextEditingController>{
    for (final key in [
      'organization_name',
      'contact_name',
      'email',
      'phone',
      'requirements',
    ])
      key: TextEditingController(),
  };
  bool _busy = false, _sent = false;
  String? _error;
  static const _background = Color(0xff081312);
  static const _surface = Color(0xff102523);
  static const _line = Color(0xff30504a);
  static const _mint = Color(0xff91f0d6);
  static const _white = Color(0xffeffaf7);
  static const _muted = Color(0xffaac3bd);

  @override
  void dispose() {
    for (final field in _fields.values) {
      field.dispose();
    }
    super.dispose();
  }

  Future<void> _send() async {
    if (_busy || !_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.submit({
        for (final entry in _fields.entries) entry.key: entry.value.text.trim(),
      });
      if (mounted) setState(() => _sent = true);
    } catch (_) {
      if (mounted)
        setState(
          () => _error = 'Could not send your enquiry. Please try again.',
        );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _showForm() {
    final context = _enquiry.currentContext;
    if (context != null)
      Scrollable.ensureVisible(
        context,
        duration: MediaQuery.disableAnimationsOf(context)
            ? Duration.zero
            : const Duration(milliseconds: 300),
      );
  }

  @override
  Widget build(BuildContext context) {
    return Theme(
      data: ThemeData.dark().copyWith(
        colorScheme: const ColorScheme.dark(
          primary: _mint,
          surface: _surface,
          onSurface: _white,
        ),
      ),
      child: Scaffold(
        backgroundColor: _background,
        appBar: AppBar(
          backgroundColor: _background,
          foregroundColor: _white,
          title: const Text('WiseInvestor  /  For organizations'),
          leading: IconButton(
            tooltip: 'Investor site',
            icon: const Icon(Icons.arrow_back),
            onPressed: () =>
                Navigator.of(context)
                    .pushNamedAndRemoveUntil('/', (_) => false),
          ),
        ),
        body: SafeArea(
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 1180),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(24, 34, 24, 42),
                      child: LayoutBuilder(
                        builder: (context, size) {
                          final wide = size.maxWidth >= 830;
                          final hero = Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text(
                                'PARTNER WITH WISEINVESTOR',
                                style: TextStyle(
                                  color: _mint,
                                  fontSize: 12,
                                  letterSpacing: 2,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(height: 14),
                              Text(
                                'Your research.\nYour clients.\nOne platform.',
                                style: TextStyle(
                                  color: _white,
                                  fontSize: wide ? 59 : 39,
                                  height: 1.05,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: -1.2,
                                ),
                              ),
                              const SizedBox(height: 18),
                              const Text(
                                'Give your advisory or research team a dedicated digital workspace, and give investors one place to access your services.',
                                style: TextStyle(
                                  color: _muted,
                                  height: 1.5,
                                  fontSize: 17,
                                ),
                              ),
                              const SizedBox(height: 22),
                              FilledButton(
                                style: FilledButton.styleFrom(
                                  backgroundColor: _mint,
                                  foregroundColor: _background,
                                ),
                                onPressed: _showForm,
                                child: const Text('Make an enquiry'),
                              ),
                            ],
                          );
                          final overview = _panel(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'YOUR ORGANIZATION WORKSPACE',
                                  style: TextStyle(
                                    color: _mint,
                                    letterSpacing: 1.2,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                const SizedBox(height: 20),
                                for (final (icon, title, detail) in const [
                                  (
                                    Icons.admin_panel_settings_outlined,
                                    'Organization admin',
                                    'Manage members and organization-specific settings.',
                                  ),
                                  (
                                    Icons.article_outlined,
                                    'Research analyst',
                                    'Create, approve and publish recommendations.',
                                  ),
                                  (
                                    Icons.account_balance_wallet_outlined,
                                    'Investor workspace',
                                    'Portfolio, strategies and supported broker connections.',
                                  ),
                                ])
                                  Padding(
                                    padding: const EdgeInsets.only(bottom: 15),
                                    child: Row(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Icon(icon, color: _mint),
                                        const SizedBox(width: 12),
                                        Expanded(
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Text(
                                                title,
                                                style: const TextStyle(
                                                  color: _white,
                                                  fontWeight: FontWeight.w700,
                                                  fontSize: 16,
                                                ),
                                              ),
                                              const SizedBox(height: 4),
                                              Text(
                                                detail,
                                                style: const TextStyle(
                                                  color: _muted,
                                                  height: 1.3,
                                                ),
                                              ),
                                            ],
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                              ],
                            ),
                          );
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              if (wide)
                                Row(
                                  crossAxisAlignment: CrossAxisAlignment.center,
                                  children: [
                                    Expanded(child: hero),
                                    const SizedBox(width: 32),
                                    Expanded(child: overview),
                                  ],
                                )
                              else ...[
                                hero,
                                const SizedBox(height: 24),
                                overview,
                              ],
                              const SizedBox(height: 52),
                              const Text(
                                'Everything you need to serve your investors',
                                style: TextStyle(
                                  color: _white,
                                  fontSize: 28,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(height: 16),
                              _featureGrid(size.maxWidth),
                              const SizedBox(height: 44),
                              KeyedSubtree(
                                key: _enquiry,
                                child: _panel(
                                  child: _sent
                                      ? const Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            Icon(
                                              Icons.check_circle_outline,
                                              color: _mint,
                                              size: 38,
                                            ),
                                            SizedBox(height: 12),
                                            Text(
                                              'Enquiry received',
                                              style: TextStyle(
                                                color: _white,
                                                fontSize: 25,
                                                fontWeight: FontWeight.w700,
                                              ),
                                            ),
                                            Text(
                                              'Our team can now review your request. An organization has not been created yet.',
                                              style: TextStyle(color: _muted),
                                            ),
                                          ],
                                        )
                                      : Form(
                                          key: _form,
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.stretch,
                                            children: [
                                              const Text(
                                                'Let’s discuss your organization',
                                                style: TextStyle(
                                                  color: _white,
                                                  fontSize: 26,
                                                  fontWeight: FontWeight.w800,
                                                ),
                                              ),
                                              const SizedBox(height: 8),
                                              const Text(
                                                'Tell us about your firm. Our team will review your enquiry and contact you using the details you provide.',
                                                style: TextStyle(
                                                  color: _muted,
                                                  height: 1.4,
                                                ),
                                              ),
                                              const SizedBox(height: 22),
                                              _field(
                                                'organization_name',
                                                'Organization name',
                                                150,
                                              ),
                                              _field(
                                                'contact_name',
                                                'Contact name',
                                                120,
                                              ),
                                              _field(
                                                'email',
                                                'Work email',
                                                254,
                                                email: true,
                                              ),
                                              _field(
                                                'phone',
                                                'Phone (optional)',
                                                40,
                                                mandatory: false,
                                              ),
                                              _field(
                                                'requirements',
                                                'Tell us about your requirements (optional)',
                                                2000,
                                                mandatory: false,
                                                lines: 3,
                                              ),
                                              if (_error != null)
                                                Text(
                                                  _error!,
                                                  style: const TextStyle(
                                                    color: Color(0xffffc1b7),
                                                  ),
                                                ),
                                              const SizedBox(height: 12),
                                              FilledButton(
                                                onPressed: _busy ? null : _send,
                                                style: FilledButton.styleFrom(
                                                  backgroundColor: _mint,
                                                  foregroundColor: _background,
                                                ),
                                                child: Text(
                                                  _busy
                                                      ? 'Sending…'
                                                      : 'Submit enquiry',
                                                ),
                                              ),
                                            ],
                                          ),
                                        ),
                                ),
                              ),
                              const SizedBox(height: 28),
                            ],
                          );
                        },
                      ),
                    ),
                  ),
                ),
                const LandingFooter(organizationPage: true),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _featureGrid(double width) {
    const features = [
      (
        Icons.groups_outlined,
        'Team and client management',
        'Separate roles and organization-specific access.',
      ),
      (
        Icons.analytics_outlined,
        'Recommendations and strategies',
        'Analyst publishing, strategy insights and paper simulation.',
      ),
      (
        Icons.credit_card_outlined,
        'Subscription tiers',
        'Organize investor access by selected membership tier.',
      ),
      (
        Icons.link_outlined,
        'Broker connectivity',
        'Supported broker onboarding and user-reviewed order workflows.',
      ),
      (
        Icons.dns_outlined,
        'Static IP inventory',
        'Organization-managed IP allocation for eligible members.',
      ),
      (
        Icons.description_outlined,
        'Public information',
        'Manage organization-specific information and help content.',
      ),
    ];
    final columns = width >= 830 ? 3 : (width >= 570 ? 2 : 1);
    Widget card((IconData, String, String) feature) {
      final (icon, title, detail) = feature;
      return _panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: _mint),
            const SizedBox(height: 10),
            Text(
              title,
              style: const TextStyle(
                color: _white,
                fontSize: 17,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 7),
            Text(detail, style: const TextStyle(color: _muted, height: 1.4)),
          ],
        ),
      );
    }

    return Column(
      children: [
        for (var offset = 0; offset < features.length; offset += columns) ...[
          if (offset > 0) const SizedBox(height: 12),
          IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var column = 0; column < columns; column++) ...[
                  if (column > 0) const SizedBox(width: 12),
                  Expanded(child: card(features[offset + column])),
                ],
              ],
            ),
          ),
        ],
      ],
    );
  }

  Widget _panel({required Widget child}) => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(
      color: _surface,
      border: Border.all(color: _line),
      borderRadius: BorderRadius.circular(18),
    ),
    child: child,
  );

  Widget _field(
    String key,
    String label,
    int length, {
    bool mandatory = true,
    bool email = false,
    int lines = 1,
  }) => Padding(
    padding: const EdgeInsets.only(bottom: 14),
    child: TextFormField(
      controller: _fields[key],
      enabled: !_busy,
      maxLength: length,
      maxLines: lines,
      keyboardType: email ? TextInputType.emailAddress : TextInputType.text,
      decoration: InputDecoration(
        labelText: label,
        border: const OutlineInputBorder(),
        counterText: '',
      ),
      validator: (value) {
        final v = (value ?? '').trim();
        if (mandatory && v.isEmpty) return 'Required';
        if (email && !RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$').hasMatch(v))
          return 'Enter a valid email address';
        return null;
      },
    ),
  );
}
