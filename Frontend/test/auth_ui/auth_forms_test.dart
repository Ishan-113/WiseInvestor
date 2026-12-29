import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/core/network/api_exception.dart';
import 'package:wise_investor/shared/authentication/authentication.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/auth_ui_test_helpers.dart';
import '../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Auth validators and error mapping', () {
    test('validators mirror backend field rules', () {
      expect(AuthValidators.email('  user@example.com  '), isNull);
      expect(AuthValidators.email('not-an-email'), isNotNull);
      expect(AuthValidators.email('a' * 250 + '@example.com'), isNotNull);
      expect(AuthValidators.firstName(''), isNotNull);
      expect(AuthValidators.lastName(''), isNull);
      expect(AuthValidators.loginPassword(''), isNotNull);
      expect(AuthValidators.loginPassword('12345'), isNull);
      expect(AuthValidators.password('Short1'), isNotNull);
      expect(AuthValidators.password('12345678'), isNotNull);
      expect(AuthValidators.password('StrongPass1'), isNull);
      expect(
        AuthValidators.confirmPassword('StrongPass1', 'StrongPass2'),
        isNotNull,
      );
      expect(AuthValidators.mobile('+919876543210'), isNull);
      expect(AuthValidators.mobile('123'), isNotNull);
      expect(AuthValidators.otp('12345'), isNotNull);
      expect(AuthValidators.otp('12a456'), isNotNull);
      expect(AuthValidators.otp('123456'), isNull);
      expect(AuthValidators.sanitizeOtp('1a2-3 456789'), '123456');
    });

    test('maps user-safe backend messages and cooldown metadata', () {
      expect(
        AuthErrorMessage.from(authFailure('INVALID_CREDENTIALS')),
        'The email or password is incorrect.',
      );
      expect(
        AuthErrorMessage.from(authFailure('EMAIL_NOT_VERIFIED')),
        'Please verify your email address before signing in.',
      );
      expect(
        AuthErrorMessage.from(
          const ApiException(
            message: 'Custom field problem',
            code: 'VALIDATION_ERROR',
          ),
        ),
        'Custom field problem',
      );
      expect(
        AuthErrorMessage.from(
          const ApiException(message: 'ignored', code: 'NETWORK_ERROR'),
        ),
        contains('connection'),
      );
      expect(
        AuthErrorMessage.from(
          const ApiException(
            message: 'Current password is incorrect.',
            code: 'INVALID_CURRENT_PASSWORD',
            statusCode: 401,
          ),
        ),
        'The current password is incorrect.',
      );
      expect(
        AuthErrorMessage.from(
          const ApiException(
            message: 'Token invalid',
            code: 'TOKEN_NOT_VALID',
            statusCode: 401,
          ),
        ),
        'Your session has expired. Please sign in again.',
      );
      expect(
        AuthErrorMessage.from(
          const ApiException(
            message: 'Unverified',
            code: 'GOOGLE_EMAIL_UNVERIFIED',
            statusCode: 401,
          ),
        ),
        'Your Google account email is not verified.',
      );

      expect(
        AuthErrorMessage.from(authFailure('ORGANIZATION_ACCESS_DENIED')),
        'Account does not exist.',
      );

      final cooldown = ApiException(
        message: 'Please wait',
        code: 'OTP_COOLDOWN',
        statusCode: 429,
        details: <String, dynamic>{'retry_after_seconds': 17},
      );
      expect(AuthErrorMessage.isCooldown(cooldown), isTrue);
      expect(AuthErrorMessage.retryAfterSeconds(cooldown), 17);
      expect(
        AuthErrorMessage.retryAfterSeconds(const ApiException(message: 'x')),
        60,
      );
    });
  });

  group('AuthLoginForm', () {
    testWidgets('validates empty fields and does not submit', (
      WidgetTester tester,
    ) async {
      var submissions = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AuthLoginForm(
              onSubmit: (_, _) async {
                submissions++;
              },
            ),
          ),
        ),
      );

      await tapAuth(tester, find.text('Sign in'));

      expect(find.text('Email is required.'), findsOneWidget);
      expect(find.text('Password is required.'), findsOneWidget);
      expect(submissions, 0);
    });

    testWidgets('submits trimmed email and preserves password case', (
      WidgetTester tester,
    ) async {
      String? email;
      String? password;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AuthLoginForm(
              onSubmit: (valueEmail, valuePassword) async {
                email = valueEmail;
                password = valuePassword;
              },
            ),
          ),
        ),
      );

      await enterField(tester, 0, '  User@Example.com  ');
      await enterField(tester, 1, 'Str0ngPass!');
      await tapAuth(tester, find.text('Sign in'));

      expect(email, 'User@Example.com');
      expect(password, 'Str0ngPass!');
    });

    testWidgets(
      'allows short or numeric passwords on login matching LoginSerializer',
      (WidgetTester tester) async {
        String? password;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: AuthLoginForm(
                onSubmit: (_, valuePassword) async {
                  password = valuePassword;
                },
              ),
            ),
          ),
        );

        await enterField(tester, 0, 'admin@example.com');
        await enterField(tester, 1, '123456');
        await tapAuth(tester, find.text('Sign in'));

        expect(password, '123456');
      },
    );

    testWidgets('toggles password visibility with an accessible control', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(body: AuthLoginForm(onSubmit: _neverSubmit)),
        ),
      );

      await enterField(tester, 1, 'Str0ngPass!');
      expect(passwordEditable(tester).obscureText, isTrue);

      await tapAuth(tester, find.byTooltip('Show password'));
      expect(passwordEditable(tester).obscureText, isFalse);

      await tapAuth(tester, find.byTooltip('Hide password'));
      expect(passwordEditable(tester).obscureText, isTrue);
    });

    testWidgets(
      'shows loading and blocks double submission, then shows a safe error',
      (WidgetTester tester) async {
        final completer = Completer<void>();
        var submissions = 0;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: AuthLoginForm(
                submittingLabel: 'Preparing verification code',
                onSubmit: (_, _) {
                  submissions++;
                  return completer.future;
                },
              ),
            ),
          ),
        );

        await enterField(tester, 0, 'user@example.com');
        await enterField(tester, 1, 'Str0ngPass!');
        await tester.tap(find.text('Sign in'));
        await pumpAuthFrame(tester);

        expect(submissions, 1);
        expect(find.byType(CircularProgressIndicator), findsOneWidget);
        expect(
          tester.widget<AppButton>(find.byType(AppButton)).isLoading,
          isTrue,
        );

        expect(find.text('Preparing verification code'), findsOneWidget);
        await tapAuth(tester, find.text('Preparing verification code'));
        expect(submissions, 1);

        completer.completeError(authFailure('INVALID_CREDENTIALS'));
        await pumpAuthFrame(tester);

        expect(
          find.text('The email or password is incorrect.'),
          findsOneWidget,
        );
        expect(find.byType(CircularProgressIndicator), findsNothing);
      },
    );
  });

  group('AuthRegistrationForm', () {
    testWidgets('validates all required fields and confirmation', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: AuthRegistrationForm(onSubmit: _submitRegistration),
          ),
        ),
      );

      await tapAuth(tester, find.text('Create account'));

      expect(find.text('First name is required.'), findsOneWidget);
      expect(find.text('Email is required.'), findsOneWidget);
      expect(find.text('Password is required.'), findsOneWidget);
      expect(find.text('Please confirm your password.'), findsOneWidget);

      await enterField(tester, 0, 'Aarav');
      await enterField(tester, 2, 'aarav@example.com');
      await enterField(tester, 4, 'StrongPass1');
      await enterField(tester, 5, 'Different1');
      await tapAuth(tester, find.text('Create account'));

      expect(find.text('Passwords do not match.'), findsOneWidget);
    });

    testWidgets('submits backend field names and optional mobile', (
      WidgetTester tester,
    ) async {
      Map<String, Object?>? submitted;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AuthRegistrationForm(
              onSubmit:
                  ({
                    required String firstName,
                    String lastName = '',
                    required String email,
                    required String password,
                    String? mobile,
                  }) async {
                    submitted = <String, Object?>{
                      'first_name': firstName,
                      'last_name': lastName,
                      'email': email,
                      'password': password,
                      'mobile': mobile,
                    };
                  },
            ),
          ),
        ),
      );

      await enterField(tester, 0, ' Aarav ');
      await enterField(tester, 1, ' Sharma ');
      await enterField(tester, 2, ' aarav@example.com ');
      await enterField(tester, 3, '+919876543210');
      await enterField(tester, 4, 'StrongPass1');
      await enterField(tester, 5, 'StrongPass1');
      await tapAuth(tester, find.text('Create account'));

      expect(submitted, <String, Object?>{
        'first_name': 'Aarav',
        'last_name': 'Sharma',
        'email': 'aarav@example.com',
        'password': 'StrongPass1',
        'mobile': '+919876543210',
      });
    });
  });

  group('AuthOtpForm', () {
    testWidgets(
      'validates and sanitizes the six-digit code before verification',
      (WidgetTester tester) async {
        String? verified;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: AuthOtpForm(
                email: 'user@example.com',
                onVerify: (_, otp) async => verified = otp,
                onResend: (_) async {},
              ),
            ),
          ),
        );

        await tapAuth(tester, find.text('Verify code'));
        expect(find.text('Enter the 6-digit code.'), findsOneWidget);

        await enterField(tester, 0, '123');
        await tapAuth(tester, find.text('Verify code'));
        expect(find.text('The code must be exactly 6 digits.'), findsOneWidget);

        await enterField(tester, 0, '12a3-4567');
        expect(fieldText(tester, 0), '123456');
        await tapAuth(tester, find.text('Verify code'));
        expect(verified, '123456');
      },
    );

    testWidgets(
      'resends then applies a cooldown and surfaces backend cooldown details',
      (WidgetTester tester) async {
        final resends = <String>[];
        Object? nextResendError;
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: AuthOtpForm(
                email: 'user@example.com',
                onVerify: (_, _) async {},
                onResend: (email) async {
                  resends.add(email);
                  final error = nextResendError;
                  if (error != null) throw error;
                },
              ),
            ),
          ),
        );

        await tapAuth(tester, find.text('Resend code'));

        expect(resends, <String>['user@example.com']);
        expect(find.text('Resend in 60s'), findsOneWidget);
        expect(find.textContaining('A new code has been sent'), findsOneWidget);

        await tester.pump(const Duration(seconds: 61));
        await pumpAuthFrame(tester);
        nextResendError = ApiException(
          message: 'Please wait',
          code: 'OTP_COOLDOWN',
          statusCode: 429,
          details: <String, dynamic>{'retry_after_seconds': 17},
        );

        await tapAuth(tester, find.text('Resend code'));

        expect(resends, <String>['user@example.com', 'user@example.com']);
        expect(
          find.text(
            'Too many attempts. Please wait a moment before trying again.',
          ),
          findsOneWidget,
        );
        expect(find.text('Resend in 17s'), findsOneWidget);
      },
    );
  });

  group('AuthLoginOtpForm', () {
    testWidgets(
      'requests a code then verifies it without generating one locally',
      (WidgetTester tester) async {
        final calls = <String>[];
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: AuthLoginOtpForm(
                onRequest: (email) async => calls.add('request:$email'),
                onResend: (email) async => calls.add('resend:$email'),
                onVerify: (email, otp) async => calls.add('verify:$email:$otp'),
              ),
            ),
          ),
        );

        await enterField(tester, 0, 'user@example.com');
        await tapAuth(tester, find.text('Send login code'));
        expect(calls, <String>['request:user@example.com']);
        expect(find.text('Verify and sign in'), findsOneWidget);

        await enterField(tester, 1, '654321');
        await tapAuth(tester, find.text('Verify and sign in'));
        expect(calls.last, 'verify:user@example.com:654321');
      },
    );
  });

  group('AuthPasswordRecoveryForm', () {
    testWidgets(
      'same password error remains visible and the same code can be retried',
      (tester) async {
        const message =
            'New password must be different from your current password.';
        final attempts = <String>[];
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: AuthPasswordRecoveryForm(
                  onRequest: (_) async {},
                  onResend: (_) async {},
                  onConfirm: (email, otp, password) async {
                    attempts.add('$otp:$password');
                    if (password == 'OldStrongPass1') {
                      throw const ApiException(
                        message: message,
                        code: 'VALIDATION_ERROR',
                        statusCode: 400,
                      );
                    }
                  },
                  onCompleted: () {},
                ),
              ),
            ),
          ),
        );
        await enterField(tester, 0, 'tester@example.com');
        await tapAuth(tester, find.text('Send reset code'));
        await enterField(tester, 1, '135790');
        await enterField(tester, 2, 'OldStrongPass1');
        await enterField(tester, 3, 'OldStrongPass1');
        await tapAuth(tester, find.text('Reset password'));
        expect(find.text(message), findsOneWidget);
        expect(
          find.text('Password updated. Sign in with your new password.'),
          findsNothing,
        );
        await enterField(tester, 2, 'DifferentPass2');
        await enterField(tester, 3, 'DifferentPass2');
        await tapAuth(tester, find.text('Reset password'));
        expect(attempts, ['135790:OldStrongPass1', '135790:DifferentPass2']);
        expect(
          find.text('Password updated. Sign in with your new password.'),
          findsOneWidget,
        );
        await tester.pump(const Duration(seconds: 1));
      },
    );

    testWidgets(
      'requests, resends, then confirms a reset with backend fields',
      (WidgetTester tester) async {
        final calls = <String>[];
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: AuthPasswordRecoveryForm(
                  onRequest: (email) async => calls.add('request:$email'),
                  onResend: (email) async => calls.add('resend:$email'),
                  onConfirm: (email, otp, password) async =>
                      calls.add('confirm:$email:$otp:$password'),
                  onCompleted: () => calls.add('completed'),
                ),
              ),
            ),
          ),
        );

        await enterField(tester, 0, 'user@example.com');
        await tapAuth(tester, find.text('Send reset code'));
        expect(calls, <String>['request:user@example.com']);
        expect(find.text('Reset password'), findsOneWidget);

        await tester.pump(const Duration(seconds: 61));
        await pumpAuthFrame(tester);
        await tapAuth(tester, find.text('Resend code'));
        expect(calls, contains('resend:user@example.com'));

        await enterField(tester, 1, '135790');
        await enterField(tester, 2, 'NewStrongPass1');
        await enterField(tester, 3, 'NewStrongPass1');
        await tapAuth(tester, find.text('Reset password'));

        expect(
          calls,
          contains('confirm:user@example.com:135790:NewStrongPass1'),
        );
        expect(
          find.text('Password updated. Sign in with your new password.'),
          findsOneWidget,
        );
      },
    );
  });
}

Future<void> _submitRegistration({
  required String firstName,
  String lastName = '',
  required String email,
  required String password,
  String? mobile,
}) async {}

EditableText passwordEditable(WidgetTester tester) {
  final finder = find.descendant(
    of: fieldAt(1),
    matching: find.byType(EditableText),
  );
  return tester.widget<EditableText>(finder.first);
}

Future<void> _neverSubmit(String email, String password) async {}
