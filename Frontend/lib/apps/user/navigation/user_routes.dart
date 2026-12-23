abstract final class UserRoutes {
  static const String home = '/';
  static String tenant(String slug, String route) =>
      '/p/${Uri.encodeComponent(slug)}${route == home ? '/landing' : route}';

  static const String forOrganizations = '/for-organizations';
  static const String login = '/login';
  static const String register = '/register';
  static const String registerOtp = '/register/verify';
  static const String guestPreview = '/guest-preview';
  static const String loginOtp = '/login/otp';
  static const String passwordRecovery = '/password-recovery';
  static const String informationHub = '/information';
  static const String informationPage = '/information/page';
  static const String informationFaqs = '/information/faqs';
  static const String informationAnnouncements = '/information/announcements';
  static const String informationAnnouncementDetail =
      '/information/announcements/detail';
  static const String informationRiskDisclosure =
      '/information/risk-disclosure';
}
