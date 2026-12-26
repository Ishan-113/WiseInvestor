import 'dart:convert';
import 'dart:js_interop';

import 'organization_model.dart';

@JS('window.wiseInvestorTakeSplashOrganization')
external JSString? _take(JSString endpoint);

OrganizationSummary? takeSplashOrganization(Uri endpoint) {
  try {
    final raw = _take(endpoint.toString().toJS)?.toDart;
    if (raw == null) return null;
    return OrganizationSummary.fromJson(jsonDecode(raw) as Map<String, dynamic>);
  } catch (_) {
    // A missing or malformed startup hint must never block the normal API read.
    return null;
  }
}
