import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/screens/auth/user_login_otp_screen.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';

void main() {
  for (final delivery in ['sent', 'failed']) {
    testWidgets('queued sign-in reports actual $delivery delivery status', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final storage = SecureStorageService(initialValues: {});
      final bootstrap = AppBootstrap.initialize(
        flavor: AppFlavor.user,
        secureStorageOverride: storage,
        httpClientOverride: MockClient((request) async {
          final path = request.url.path;
          expect(request.headers['Authorization'], isNull);
          final data = path.endsWith('/auth/login/')
              ? {'challenge': 'fixture-challenge', 'delivery_status': 'queued'}
              : {'delivery_status': delivery};
          return http.Response(
            jsonEncode({'success': true, 'data': data}),
            200,
            headers: {'content-type': 'application/json'},
          );
        }),
      );
      addTearDown(bootstrap.authService.dispose);
      // Run network-shaped fixture before widget timers are started.
      final challenge = await bootstrap.authService.login(
        email: 'fixture@example.test',
        password: 'FixturePassword!',
      );
      await tester.pumpWidget(
        MaterialApp(
          home: UserLoginOtpScreen(
            authService: bootstrap.authService,
            email: 'fixture@example.test',
            challenge: challenge,
          ),
        ),
      );
      expect(
        find.textContaining('We are sending your email code'),
        findsOneWidget,
      );
      expect(bootstrap.authService.isAuthenticated, isFalse);
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(
        find.textContaining(
          delivery == 'sent'
              ? 'accepted by the mail server'
              : 'could not send your code',
        ),
        findsOneWidget,
      );
      expect(find.textContaining('Resend in'), findsOneWidget);
      expect(await storage.getAccessToken(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }
}
