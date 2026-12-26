import '../../../../core/organizations/organization_model.dart';

class InformationPageRouteArguments {
  const InformationPageRouteArguments({
    required this.slug,
    required this.title,
    this.organization,
  });

  final String slug;
  final String title;
  final OrganizationSummary? organization;
}

class InformationPageCatalogEntry {
  const InformationPageCatalogEntry({required this.slug, required this.title});

  final String slug;
  final String title;
}

const informationPageCatalog = <InformationPageCatalogEntry>[
  InformationPageCatalogEntry(slug: 'about-us', title: 'About Us'),
  InformationPageCatalogEntry(slug: 'how-it-works', title: 'How It Works'),
  InformationPageCatalogEntry(slug: 'contact-us', title: 'Contact Us'),
  InformationPageCatalogEntry(
    slug: 'terms-and-conditions',
    title: 'Terms & Conditions',
  ),
  InformationPageCatalogEntry(slug: 'privacy-policy', title: 'Privacy Policy'),
  InformationPageCatalogEntry(
    slug: 'cookie-policy',
    title: 'Cookie & Browser Storage Policy',
  ),
  InformationPageCatalogEntry(slug: 'investor-charter', title: 'Investor Charter'),
  InformationPageCatalogEntry(slug: 'disclaimer', title: 'Disclaimer'),
  InformationPageCatalogEntry(
    slug: 'refund-cancellation-policy',
    title: 'Refund & Cancellation Policy',
  ),
  InformationPageCatalogEntry(
    slug: 'grievance-redressal',
    title: 'Grievance Redressal',
  ),
  InformationPageCatalogEntry(slug: 'help-support', title: 'Help & Support'),
  InformationPageCatalogEntry(
    slug: 'subscription-information',
    title: 'Subscription Information',
  ),
  InformationPageCatalogEntry(
    slug: 'broker-connection-guide',
    title: 'Broker Connection Guide',
  ),
];

String informationPageTitle(String slug) {
  if (slug == 'customer-reviews') return 'Customer Reviews';
  for (final entry in informationPageCatalog) {
    if (entry.slug == slug) return entry.title;
  }
  return 'Information page';
}
