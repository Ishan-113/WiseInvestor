import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/app/user_app.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';

import '../support/fake_auth_service.dart';

void main() {
  testWidgets(
    'theme bootstrap does not create a navigator that can reset a deep link',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      final prefs = await SharedPreferences.getInstance();
      final pending = Completer<SharedPreferences>();
      final bootstrap = AppBootstrap.initialize(
        flavor: AppFlavor.user,
        authServiceOverride: FakeAuthService(),
      );
      await tester.pumpWidget(
        UserApp(bootstrap: bootstrap, preferencesLoader: () => pending.future),
      );
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(find.byType(Navigator), findsNothing);
      pending.complete(prefs);
      await tester.pumpAndSettle();
      expect(find.byType(Navigator), findsOneWidget);
      expect(find.text('Sign in to your account'), findsOneWidget);
    },
  );
}
