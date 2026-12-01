import 'package:material_ui/material_ui.dart';
import 'screens/admin_shell.dart';
import 'screens/login_screen.dart';
import 'services/api_client.dart';
import 'theme/glass_theme.dart';

void main() {
  runApp(WiseInvestorAdminApp(api: AdminApiClient()));
}

class WiseInvestorAdminApp extends StatefulWidget {
  final AdminApiClient api;

  const WiseInvestorAdminApp({super.key, required this.api});

  @override
  State<WiseInvestorAdminApp> createState() => _WiseInvestorAdminAppState();
}

class _WiseInvestorAdminAppState extends State<WiseInvestorAdminApp> {
  @override
  void initState() {
    super.initState();
    widget.api.addListener(_onAuthChanged);
  }

  @override
  void dispose() {
    widget.api.removeListener(_onAuthChanged);
    super.dispose();
  }

  void _onAuthChanged() => setState(() {});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'WiseInvestor Admin',
      debugShowCheckedModeBanner: false,
      theme: buildGlassTheme(),
      home: widget.api.isAuthenticated
          ? AdminShell(api: widget.api)
          : LoginScreen(api: widget.api),
    );
  }
}
