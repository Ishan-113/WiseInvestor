import 'package:material_ui/material_ui.dart';

import '../navigation/user_routes.dart';
import '../../../core/organizations/organization_model.dart';
import '../../../shared/themes/app_colors.dart';
import '../../../shared/components/display/intuvane_brand.dart';

const _ink = Color(0xff081312);
const _panel = Color(0xff102523);
const _mint = Color(0xff91f0d6);
const _white = Color(0xffeffaf7);
const _muted = Color(0xffaac3bd);

class _LandingSkin {
  const _LandingSkin({
    this.ink = _ink,
    this.panel = _panel,
    this.accent = _mint,
    this.border = const Color(0xff30504a),
    this.footer = const Color(0xff101f1b),
    this.hero = const Color(0xff193d35),
  });

  factory _LandingSkin.forOrganization(OrganizationSummary? organization) {
    final seed = AppColors.parseBrand(organization?.brandColor);
    if (seed == AppColors.brandTeal) return const _LandingSkin();
    final palette = AppColors.tenantPalette(seed, Brightness.dark);
    final hero = Color.lerp(palette.surface, palette.interactivePrimary, .10)!;
    return _LandingSkin(
      ink: palette.background,
      panel: palette.surface,
      accent: AppColors.readableOn(palette.interactivePrimary, hero),
      border: palette.border,
      footer: palette.surfaceSubtle,
      hero: hero,
    );
  }

  final Color ink, panel, accent, border, footer, hero;
  Color get onAccent => AppColors.readableOn(ink, accent);
}

class UserLandingScreen extends StatelessWidget {
  const UserLandingScreen({super.key, this.organization, this.imageBaseUri});
  final OrganizationSummary? organization;
  final Uri? imageBaseUri;

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    final skin = _LandingSkin.forOrganization(organization);
    return Scaffold(
      backgroundColor: skin.ink,
      body: SafeArea(
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 1220),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(24, 22, 24, 40),
                    child: LayoutBuilder(
                      builder: (context, constraints) {
                        final wide = constraints.maxWidth >= 850;
                        final cardColumns = constraints.maxWidth >= 1000
                            ? 4
                            : constraints.maxWidth >= 550
                            ? 2
                            : 1;
                        final features = [
                          (
                            Icons.account_balance_wallet_outlined,
                            organization?.landingText(
                                  'portfolio_title',
                                  'Portfolio',
                                ) ??
                                'Portfolio',
                            organization?.landingText(
                                  'portfolio_text',
                                  'See your holdings and positions from connected brokers.',
                                ) ??
                                'See your holdings and positions from connected brokers.',
                          ),
                          (
                            Icons.article_outlined,
                            organization?.landingText(
                                  'research_title',
                                  'Analyst research',
                                ) ??
                                'Analyst research',
                            organization?.landingText(
                                  'research_text',
                                  'Read published recommendations in your organization.',
                                ) ??
                                'Read published recommendations in your organization.',
                          ),
                          (
                            Icons.science_outlined,
                            organization?.landingText(
                                  'strategies_title',
                                  'Strategy signals',
                                ) ??
                                'Strategy signals',
                            organization?.landingText(
                                  'strategies_text',
                                  'Review available published signals and explore simulated strategies.',
                                ) ??
                                'Review available published signals and explore simulated strategies.',
                          ),
                          (
                            Icons.rate_review_outlined,
                            organization?.landingText(
                                  'reviews_title',
                                  'Customer reviews',
                                ) ??
                                'Customer reviews',
                            organization?.landingText(
                                  'reviews_text',
                                  'Read published customer feedback.',
                                ) ??
                                'Read published customer feedback.',
                          ),
                        ];
                        return Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Wrap(
                              alignment: WrapAlignment.spaceBetween,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              spacing: 10,
                              children: [
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    if (organization != null &&
                                        organization!.logoUrl.isNotEmpty)
                                      Image.network(
                                        imageBaseUri
                                                ?.resolve(organization!.logoUrl)
                                                .toString() ??
                                            organization!.logoUrl,
                                        width: 32,
                                        height: 32,
                                        fit: BoxFit.contain,
                                        excludeFromSemantics: true,
                                        errorBuilder: (_, _, _) =>
                                            const SizedBox.shrink(),
                                      )
                                    else if (organization == null)
                                      const IntuvaneMark(
                                        size: 38,
                                        onDark: true,
                                      ),
                                    if (organization == null ||
                                        organization!.logoUrl.isNotEmpty)
                                      const SizedBox(width: 9),
                                    Text(
                                      organization?.name ?? 'Intuvane',
                                      style: const TextStyle(
                                        color: _white,
                                        fontSize: 20,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ],
                                ),
                                if (organization == null)
                                  TextButton(
                                    style: TextButton.styleFrom(
                                      foregroundColor: skin.accent,
                                    ),
                                    onPressed: () => Navigator.of(context)
                                        .pushNamed(UserRoutes.forOrganizations),
                                    child: const Text(
                                      'For organizations',
                                      textAlign: TextAlign.end,
                                    ),
                                  ),
                              ],
                            ),
                            SizedBox(height: wide ? 82 : 38),
                            TweenAnimationBuilder<double>(
                              tween: Tween(begin: reduceMotion ? 1 : 0, end: 1),
                              duration: reduceMotion
                                  ? Duration.zero
                                  : const Duration(milliseconds: 460),
                              curve: Curves.easeOut,
                              builder: (_, value, child) => Opacity(
                                opacity: value,
                                child: Transform.translate(
                                  offset: Offset(0, 12 * (1 - value)),
                                  child: child,
                                ),
                              ),
                              child: wide
                                  ? Row(
                                      children: [
                                        Expanded(
                                          child: _Intro(
                                            wide: wide,
                                            organization: organization,
                                          ),
                                        ),
                                        const SizedBox(width: 44),
                                        Expanded(
                                          child: organization?.slug == 'rmb'
                                              ? _WorkspaceCard(skin: skin)
                                              : _DemoCard(skin: skin),
                                        ),
                                      ],
                                    )
                                  : Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.stretch,
                                      children: [
                                        _Intro(
                                          wide: wide,
                                          organization: organization,
                                        ),
                                        const SizedBox(height: 32),
                                        organization?.slug == 'rmb'
                                            ? _WorkspaceCard(skin: skin)
                                            : _DemoCard(skin: skin),
                                      ],
                                    ),
                            ),
                            SizedBox(height: wide ? 72 : 40),
                            Text(
                              organization?.landingText(
                                    'features_title',
                                    'Inside your workspace',
                                  ) ??
                                  'Inside your workspace',
                              style: const TextStyle(
                                color: _white,
                                fontSize: 25,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 16),
                            Column(
                              children: [
                                for (
                                  var rowStart = 0;
                                  rowStart < features.length;
                                  rowStart += cardColumns
                                )
                                  Padding(
                                    padding: EdgeInsets.only(
                                      bottom:
                                          rowStart + cardColumns <
                                              features.length
                                          ? 12
                                          : 0,
                                    ),
                                    child: IntrinsicHeight(
                                      child: Row(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.stretch,
                                        children: [
                                          for (
                                            var index = rowStart;
                                            index < rowStart + cardColumns &&
                                                index < features.length;
                                            index++
                                          ) ...[
                                            if (index > rowStart)
                                              const SizedBox(width: 12),
                                            Expanded(
                                              child: _Feature(
                                                features[index].$1,
                                                features[index].$2,
                                                features[index].$3,
                                                skin,
                                                onTap:
                                                    features[index].$1 ==
                                                            Icons
                                                                .rate_review_outlined &&
                                                        organization != null
                                                    ? () =>
                                                          Navigator.of(
                                                            context,
                                                          ).pushNamed(
                                                            UserRoutes.tenant(
                                                              organization!
                                                                  .slug,
                                                              '${UserRoutes.informationPage}/customer-reviews',
                                                            ),
                                                          )
                                                    : null,
                                              ),
                                            ),
                                          ],
                                        ],
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                          ],
                        );
                      },
                    ),
                  ),
                ),
              ),
              LandingFooter(
                organization: organization,
                imageBaseUri: imageBaseUri,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class LandingFooter extends StatelessWidget {
  const LandingFooter({
    super.key,
    this.organizationPage = false,
    this.organization,
    this.imageBaseUri,
  });
  final OrganizationSummary? organization;

  final bool organizationPage;
  final Uri? imageBaseUri;

  @override
  Widget build(BuildContext context) {
    final skin = _LandingSkin.forOrganization(organization);
    final groups = <(String, List<(String, String, String?)>)>[
      (
        'Platform',
        [
          ('Home', '', null),
          if (!organizationPage) ('Register', UserRoutes.register, null),
          if (!organizationPage) ('Account', UserRoutes.login, null),
        ],
      ),
      (
        'Resources',
        [
          ('How it works', UserRoutes.informationPage, 'how-it-works'),
          (
            'Broker connection guide',
            UserRoutes.informationPage,
            'broker-connection-guide',
          ),
          (
            'Subscription information',
            UserRoutes.informationPage,
            'subscription-information',
          ),
        ],
      ),
      (
        'Company',
        [
          if (organization == null)
            ('For organizations', UserRoutes.forOrganizations, null),
          ('About us', UserRoutes.informationPage, 'about-us'),
          ('Contact us', UserRoutes.informationPage, 'contact-us'),
        ],
      ),
      (
        'Support',
        [
          ('Questions and answers', UserRoutes.informationFaqs, null),
          ('Help & support', UserRoutes.informationPage, 'help-support'),
          ('Announcements', UserRoutes.informationAnnouncements, null),
          if (!organizationPage)
            ('Forgot password?', UserRoutes.passwordRecovery, null),
        ],
      ),
      (
        'Legal',
        [
          ('Privacy policy', UserRoutes.informationPage, 'privacy-policy'),
          (
            'Cookie & browser storage policy',
            UserRoutes.informationPage,
            'cookie-policy',
          ),
          ('Investor Charter', UserRoutes.informationPage, 'investor-charter'),
          (
            'Terms & conditions',
            UserRoutes.informationPage,
            'terms-and-conditions',
          ),
          ('Risk disclosure', UserRoutes.informationRiskDisclosure, null),
          ('Disclaimer', UserRoutes.informationPage, 'disclaimer'),
          (
            'Refund & cancellation',
            UserRoutes.informationPage,
            'refund-cancellation-policy',
          ),
          (
            'Grievance redressal',
            UserRoutes.informationPage,
            'grievance-redressal',
          ),
        ],
      ),
    ];
    return DecoratedBox(
      decoration: BoxDecoration(
        color: skin.footer,
        border: Border(top: BorderSide(color: skin.border)),
      ),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1220),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 34, 24, 22),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final width = constraints.maxWidth;
                final wide = width >= 980;
                final brandWidth = wide ? width * .23 : width;
                final columns = wide
                    ? groups.length
                    : (width >= 620 ? 3 : (width >= 250 ? 2 : 1));
                const gap = 14.0;
                final linksWidth = wide ? width - brandWidth - gap : width;
                final columnWidth =
                    (linksWidth - (columns - 1) * gap) / columns;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Wrap(
                      spacing: gap,
                      runSpacing: 22,
                      children: [
                        SizedBox(
                          width: brandWidth,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  if (organization != null &&
                                      organization!.logoUrl.isNotEmpty)
                                    Image.network(
                                      imageBaseUri
                                              ?.resolve(organization!.logoUrl)
                                              .toString() ??
                                          organization!.logoUrl,
                                      width: 28,
                                      height: 28,
                                      fit: BoxFit.contain,
                                      excludeFromSemantics: true,
                                      errorBuilder: (_, _, _) =>
                                          const SizedBox.shrink(),
                                    )
                                  else if (organization == null)
                                    const IntuvaneMark(size: 32, onDark: true),
                                  if (organization == null ||
                                      organization!.logoUrl.isNotEmpty)
                                    const SizedBox(width: 8),
                                  Flexible(
                                    child: Text(
                                      organization?.name ?? 'Intuvane',
                                      style: const TextStyle(
                                        color: _white,
                                        fontSize: 22,
                                        fontWeight: FontWeight.w800,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 9),
                              Text(
                                organizationPage
                                    ? 'A platform for research and advisory organizations.'
                                    : organization?.landingText(
                                            'footer_text',
                                            organization!.description.isNotEmpty
                                                ? organization!.description
                                                : 'A workspace for your portfolio, analyst research, and published strategy signals.',
                                          ) ??
                                          'A workspace for your portfolio, analyst research, and published strategy signals.',
                                style: const TextStyle(
                                  color: _muted,
                                  height: 1.5,
                                ),
                              ),
                            ],
                          ),
                        ),
                        for (final (title, links) in groups)
                          SizedBox(
                            width: columnWidth,
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  title,
                                  style: const TextStyle(
                                    color: _white,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                for (final (label, route, slug) in links)
                                  TextButton(
                                    style: TextButton.styleFrom(
                                      alignment: Alignment.centerLeft,
                                      padding: EdgeInsets.zero,
                                      minimumSize: const Size(0, 38),
                                      foregroundColor: _muted,
                                    ),
                                    onPressed: () {
                                      if (route.isEmpty && organizationPage) {
                                        Navigator.of(context)
                                            .pushNamedAndRemoveUntil(
                                              UserRoutes.home,
                                              (_) => false,
                                            );
                                      } else if (route.isEmpty) {
                                        final scroll = Scrollable.of(context)
                                            .position;
                                        if (MediaQuery.disableAnimationsOf(
                                          context,
                                        )) {
                                          scroll.jumpTo(0);
                                        } else {
                                          scroll.animateTo(
                                            0,
                                            duration: const Duration(
                                              milliseconds: 280,
                                            ),
                                            curve: Curves.easeOut,
                                          );
                                        }
                                      } else {
                                        Navigator.of(context).pushNamed(
                                          organization == null
                                              ? route
                                              : UserRoutes.tenant(
                                                  organization!.slug,
                                                  route ==
                                                          UserRoutes
                                                              .informationPage
                                                      ? '$route/$slug'
                                                      : route,
                                                ),
                                          arguments:
                                              route ==
                                                      UserRoutes
                                                          .informationPage ||
                                                  route ==
                                                      UserRoutes
                                                          .informationFaqs ||
                                                  route ==
                                                      UserRoutes
                                                          .informationRiskDisclosure ||
                                                  route ==
                                                      UserRoutes
                                                          .informationAnnouncements
                                              ? {
                                                  'platform':
                                                      organization == null,
                                                  'slug': slug,
                                                }
                                              : slug,
                                        );
                                      }
                                    },
                                    child: Text(label),
                                  ),
                              ],
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 24),
                    const Divider(color: Color(0xff30504a)),
                    const SizedBox(height: 9),
                    Wrap(
                      alignment: WrapAlignment.spaceBetween,
                      spacing: 14,
                      runSpacing: 8,
                      children: [
                        Text(
                          '2026 ${organization?.name ?? 'Intuvane'}',
                          style: const TextStyle(color: _muted, fontSize: 12),
                        ),
                        if (organization?.slug != 'rmb')
                          Text(
                            organizationPage
                                ? 'Organization onboarding is subject to review.'
                                : 'Dashboard preview uses demo data.',
                            style: const TextStyle(color: _muted, fontSize: 12),
                          ),
                      ],
                    ),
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

class _Intro extends StatelessWidget {
  const _Intro({required this.wide, this.organization});
  final bool wide;
  final OrganizationSummary? organization;

  @override
  Widget build(BuildContext context) {
    final navigator = Navigator.of(context);
    final skin = _LandingSkin.forOrganization(organization);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          organization?.landingText('hero_eyebrow', 'THE INVESTOR WORKSPACE') ??
              'THE INVESTOR WORKSPACE',
          style: TextStyle(
            color: skin.accent,
            fontSize: 12,
            fontWeight: FontWeight.w800,
            letterSpacing: 2,
          ),
        ),
        const SizedBox(height: 16),
        Text(
          organization?.landingText(
                'hero_title',
                'Your portfolio.\nYour next move.',
              ) ??
              'Your portfolio.\nYour next move.',
          style: TextStyle(
            color: _white,
            fontSize: wide ? 61 : 44,
            height: 1.03,
            fontWeight: FontWeight.w800,
            letterSpacing: -1.7,
          ),
        ),
        const SizedBox(height: 18),
        Text(
          organization?.welcomeMessage.isNotEmpty == true
              ? organization!.welcomeMessage
              : organization?.description.isNotEmpty == true
              ? organization!.description
              : 'See your portfolio, read analyst recommendations, and review published strategy signals in one workspace.',
          style: TextStyle(color: _muted, fontSize: 17, height: 1.5),
        ),
        const SizedBox(height: 24),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            FilledButton(
              style: FilledButton.styleFrom(
                backgroundColor: skin.accent,
                foregroundColor: skin.onAccent,
              ),
              onPressed: () => navigator.pushNamed(
                organization == null
                    ? UserRoutes.register
                    : UserRoutes.tenant(
                        organization!.slug,
                        UserRoutes.register,
                      ),
              ),
              child: const Text('Create account'),
            ),
            OutlinedButton(
              style: OutlinedButton.styleFrom(
                foregroundColor: _white,
                side: const BorderSide(color: _muted),
              ),
              onPressed: () => navigator.pushNamed(
                organization == null
                    ? UserRoutes.login
                    : UserRoutes.tenant(organization!.slug, UserRoutes.login),
              ),
              child: const Text('Sign in'),
            ),
          ],
        ),
        const SizedBox(height: 9),
        const Text(
          'Create a free account to explore your workspace.',
          style: TextStyle(color: _muted),
        ),
      ],
    );
  }
}

BoxDecoration _surface(_LandingSkin skin, {bool hero = false}) => BoxDecoration(
  color: skin.panel,
  borderRadius: BorderRadius.circular(hero ? 24 : 16),
  border: Border.all(color: skin.border),
  gradient: hero
      ? LinearGradient(
          begin: Alignment.topRight,
          end: Alignment.bottomLeft,
          colors: [skin.hero, skin.panel],
        )
      : null,
);

class _WorkspaceCard extends StatelessWidget {
  const _WorkspaceCard({required this.skin});
  final _LandingSkin skin;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(22),
    decoration: _surface(skin, hero: true),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'Your investing workspace',
          style: TextStyle(
            color: _white,
            fontWeight: FontWeight.w700,
            fontSize: 22,
          ),
        ),
        const SizedBox(height: 8),
        const Text(
          'Review information before making investment decisions.',
          style: TextStyle(color: _muted, height: 1.4),
        ),
        const SizedBox(height: 18),
        for (final (icon, title, subtitle) in [
          (
            Icons.account_balance_wallet_outlined,
            'Portfolio',
            'View holdings from supported broker connections.',
          ),
          (
            Icons.analytics_outlined,
            'Research',
            'Explore published recommendations and disclosures.',
          ),
          (
            Icons.fact_check_outlined,
            'Your decisions',
            'Review order details and confirm individually.',
          ),
        ]) ...[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, color: skin.accent, size: 25),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: const TextStyle(
                        color: _white,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      subtitle,
                      style: const TextStyle(color: _muted, height: 1.4),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
        ],
      ],
    ),
  );
}

class _DemoCard extends StatelessWidget {
  const _DemoCard({required this.skin});
  final _LandingSkin skin;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(22),
    decoration: _surface(skin, hero: true),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'Portfolio preview',
          style: TextStyle(
            color: _white,
            fontWeight: FontWeight.w700,
            fontSize: 17,
          ),
        ),
        const SizedBox(height: 24),
        const Text(
          'ILLUSTRATIVE BALANCE',
          style: TextStyle(color: _muted, fontSize: 11, letterSpacing: 1.4),
        ),
        const Text(
          '₹2,40,000',
          style: TextStyle(
            color: _white,
            fontSize: 34,
            fontWeight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 22),
        SizedBox(
          width: double.infinity,
          height: 92,
          child: ExcludeSemantics(
            child: CustomPaint(painter: _DemoTrend(skin)),
          ),
        ),
        const SizedBox(height: 12),
        const Text(
          'Illustration only · not actual performance',
          style: TextStyle(color: _muted, fontSize: 12),
        ),
      ],
    ),
  );
}

class _DemoTrend extends CustomPainter {
  const _DemoTrend(this.skin);
  final _LandingSkin skin;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final grid = Paint()..color = skin.border;
    for (final ratio in const [.15, .50, .85]) {
      canvas.drawLine(Offset(0, h * ratio), Offset(w, h * ratio), grid);
    }
    final line = Path()
      ..moveTo(0, h * .65)
      ..cubicTo(w * .14, h * .78, w * .22, h * .26, w * .35, h * .42)
      ..cubicTo(w * .47, h * .62, w * .59, h * .12, w * .72, h * .34)
      ..cubicTo(w * .86, h * .62, w * .89, h * .26, w, h * .37);
    final area = Path.from(line)
      ..lineTo(w, h)
      ..lineTo(0, h)
      ..close();
    canvas.drawPath(
      area,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [
            skin.accent.withValues(alpha: .33),
            skin.accent.withValues(alpha: 0),
          ],
        ).createShader(Offset.zero & size),
    );
    canvas.drawPath(
      line,
      Paint()
        ..color = skin.accent
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.4,
    );
  }

  @override
  bool shouldRepaint(_DemoTrend oldDelegate) =>
      oldDelegate.skin.accent != skin.accent ||
      oldDelegate.skin.border != skin.border;
}

class _Feature extends StatelessWidget {
  const _Feature(
    this.icon,
    this.title,
    this.description,
    this.skin, {
    this.onTap,
  });
  final VoidCallback? onTap;
  final _LandingSkin skin;
  final IconData icon;
  final String title, description;

  @override
  Widget build(BuildContext context) {
    final content = Container(
      padding: const EdgeInsets.all(17),
      decoration: _surface(skin),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: skin.accent, size: 22),
          const SizedBox(height: 10),
          Text(
            title,
            style: const TextStyle(
              color: _white,
              fontSize: 16,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 5),
          Text(description, style: const TextStyle(color: _muted, height: 1.4)),
          if (onTap != null) ...[
            const SizedBox(height: 8),
            Text(
              'Read reviews >',
              style: TextStyle(color: skin.accent, fontWeight: FontWeight.w700),
            ),
          ],
        ],
      ),
    );
    if (onTap == null) return content;
    return Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(16),
        child: content,
      ),
    );
  }
}
