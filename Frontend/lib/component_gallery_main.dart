import 'package:material_ui/material_ui.dart';

import 'shared/components/components.dart';

/// Development-only entry point for inspecting the WiseInvestor shared component library.
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const ComponentGalleryScreen());
}
