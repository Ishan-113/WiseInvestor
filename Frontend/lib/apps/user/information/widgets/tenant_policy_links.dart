import 'package:material_ui/material_ui.dart';

import '../../navigation/user_routes.dart';

/// Discoverable policy links; these never record or imply acceptance.
/// The existing tenant CMS handles unpublished content and organization scope.
class TenantPolicyLinks extends StatelessWidget {
  const TenantPolicyLinks({
    super.key,
    required this.organizationSlug,
    this.includeRefund = false,
  });

  final String? organizationSlug;
  final bool includeRefund;

  @override
  Widget build(BuildContext context) {
    final slug = organizationSlug;
    if (slug == null || slug.isEmpty) return const SizedBox.shrink();
    return Wrap(
      alignment: WrapAlignment.start,
      children: [
        for (final (label, page) in [
          ('Privacy policy', 'privacy-policy'),
          ('Terms & conditions', 'terms-and-conditions'),
          ('Cookie & browser storage policy', 'cookie-policy'),
          if (includeRefund)
            ('Refund & cancellation policy', 'refund-cancellation-policy'),
        ])
          TextButton(
            onPressed: () => Navigator.of(context).pushNamed(
              UserRoutes.tenant(slug, '${UserRoutes.informationPage}/$page'),
            ),
            child: Text(label),
          ),
      ],
    );
  }
}
