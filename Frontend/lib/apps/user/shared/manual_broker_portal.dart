import 'package:url_launcher/url_launcher.dart';

/// Fixed official customer trading portal URLs. These are not order deep links.
/// Never use a URL supplied by an account, recommendation, or broker API.
Uri? manualBrokerPortalUri(String brokerCode) {
  final url = switch (brokerCode.trim().toUpperCase()) {
    'ZERODHA' => 'https://kite.zerodha.com/',
    'DHAN' => 'https://web.dhan.co/',
    'SHOONYA' => 'https://trade.shoonya.com/',
    'ANGELONE' || 'ANGEL_ONE' => 'https://www.angelone.in/login/',
    'GROWW' => 'https://groww.in/login',
    'ALICEBLUE' || 'ALICE_BLUE' => 'https://ant.aliceblueonline.com/',
    'UPSTOX' => 'https://pro.upstox.com/',
    _ => null,
  };
  return url == null ? null : Uri.parse(url);
}

/// Open only the broker's official login/trading portal on deliberate user action.
/// No client ID, token, order details or authorization parameters are supplied.
Future<bool> openManualBrokerPortal(String brokerCode) async {
  final uri = manualBrokerPortalUri(brokerCode);
  if (uri == null) return false;
  try {
    return await launchUrl(uri, mode: LaunchMode.externalApplication);
  } catch (_) {
    return false;
  }
}
