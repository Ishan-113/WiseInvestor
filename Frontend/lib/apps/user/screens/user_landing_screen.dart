import 'package:material_ui/material_ui.dart';

import '../navigation/user_routes.dart';
import '../../../core/organizations/organization_model.dart';

const _ink = Color(0xff081312);
const _panel = Color(0xff102523);
const _mint = Color(0xff91f0d6);
const _white = Color(0xffeffaf7);
const _muted = Color(0xffaac3bd);

class UserLandingScreen extends StatelessWidget {
  const UserLandingScreen({super.key, this.organization, this.imageBaseUri});
  final OrganizationSummary? organization;
  final Uri? imageBaseUri;

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    return Scaffold(
      backgroundColor: _ink,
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
                                        errorBuilder: (_, _, _) => const Icon(
                                          Icons.insights_rounded,
                                          color: _mint,
                                        ),
                                      )
                                    else
                                      const Icon(
                                        Icons.insights_rounded,
                                        color: _mint,
                                        size: 25,
                                      ),
                                    const SizedBox(width: 9),
                                    Text(
                                      organization?.name ?? 'WiseInvestor',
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
                                      foregroundColor: _mint,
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
                                        const Expanded(child: _DemoCard()),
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
                                        const _DemoCard(),
                                      ],
                                    ),
                            ),
                            SizedBox(height: wide ? 72 : 40),
                            const Text(
                              'Inside your workspace',
                              style: TextStyle(
                                color: _white,
                                fontSize: 25,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 16),
                            Wrap(
                              spacing: 12,
                              runSpacing: 12,
                              children: [
                                for (final feature in const [
                                  (
                                    Icons.account_balance_wallet_outlined,
                                    'Portfolio',
                                    'See your holdings and positions from connected brokers.',
                                  ),
                                  (
                                    Icons.article_outlined,
                                    'Analyst research',
                                    'Read published recommendations in your organization.',
                                  ),
                                  (
                                    Icons.science_outlined,
                                    'Live strategies',
                                    'Review eligible live signals and explore simulated strategies.',
                                  ),
                                ])
                                  SizedBox(
                                    width: wide
                                        ? (constraints.maxWidth - 24) / 3
                                        : constraints.maxWidth,
                                    child: _Feature(
                                      feature.$1,
                                      feature.$2,
                                      feature.$3,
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
              LandingFooter(organization: organization),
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
  });
  final OrganizationSummary? organization;

  final bool organizationPage;

  @override
  Widget build(BuildContext context) {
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
      decoration: const BoxDecoration(
        color: Color(0xff101f1b),
        border: Border(top: BorderSide(color: Color(0xff30504a))),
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
                                  const Icon(
                                    Icons.insights_rounded,
                                    color: _mint,
                                    size: 22,
                                  ),
                                  const SizedBox(width: 8),
                                  Flexible(
                                    child: Text(
                                      organization?.name ?? 'WiseInvestor',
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
                                    : (organization?.description.isNotEmpty ==
                                              true
                                          ? organization!.description
                                          : 'A workspace for your portfolio, analyst research, and live strategy signals.'),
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
                          '2026 ${organization?.name ?? 'WiseInvestor'}',
                          style: const TextStyle(color: _muted, fontSize: 12),
                        ),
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'THE INVESTOR WORKSPACE',
          style: TextStyle(
            color: _mint,
            fontSize: 12,
            fontWeight: FontWeight.w800,
            letterSpacing: 2,
          ),
        ),
        const SizedBox(height: 16),
        Text(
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
              : 'See your portfolio, read analyst recommendations, and review live strategy signals in one workspace.',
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
                backgroundColor: _mint,
                foregroundColor: _ink,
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

BoxDecoration _surface({bool hero = false}) => BoxDecoration(
  color: _panel,
  borderRadius: BorderRadius.circular(hero ? 24 : 16),
  border: Border.all(color: const Color(0xff30504a)),
  gradient: hero
      ? const LinearGradient(
          begin: Alignment.topRight,
          end: Alignment.bottomLeft,
          colors: [Color(0xff193d35), Color(0xff101c1d)],
        )
      : null,
);

class _DemoCard extends StatelessWidget {
  const _DemoCard();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(22),
    decoration: _surface(hero: true),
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
        const SizedBox(
          width: double.infinity,
          height: 92,
          child: ExcludeSemantics(child: CustomPaint(painter: _DemoTrend())),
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
  const _DemoTrend();

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final grid = Paint()..color = const Color(0xff30504a);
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
        ..shader = const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0x5591f0d6), Color(0x0091f0d6)],
        ).createShader(Offset.zero & size),
    );
    canvas.drawPath(
      line,
      Paint()
        ..color = _mint
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.4,
    );
  }

  @override
  bool shouldRepaint(_DemoTrend oldDelegate) => false;
}

class _Feature extends StatelessWidget {
  const _Feature(this.icon, this.title, this.description);
  final IconData icon;
  final String title, description;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(17),
    decoration: _surface(),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, color: _mint, size: 22),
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
      ],
    ),
  );
}
