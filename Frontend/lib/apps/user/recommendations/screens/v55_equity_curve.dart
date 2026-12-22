import 'package:material_ui/material_ui.dart';

import 'v55_equity_data.dart';

class V55EquityCurve extends StatelessWidget {
  const V55EquityCurve({super.key});
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return LayoutBuilder(
      builder: (_, box) => Semantics(
        image: true,
        label:
            'Simulated equity, January 2022 to November 2026. '
            'Starts at one lakh rupees and ends near 3.05 lakh. After modeled costs.',
        child: SizedBox(
          key: const Key('v55-equity-curve'),
          width: double.infinity,
          height: box.maxWidth < 440 ? 142 : 207,
          child: CustomPaint(
            painter: _Plot(
              theme.colorScheme.onSurfaceVariant,
              theme.colorScheme.outlineVariant,
              theme.brightness == Brightness.dark
                  ? const Color(0xff78dace)
                  : const Color(0xff087660),
            ),
          ),
        ),
      ),
    );
  }
}

class _Plot extends CustomPainter {
  const _Plot(this.ink, this.grid, this.accent);
  final Color ink, grid, accent;
  @override
  void paint(Canvas canvas, Size size) {
    final plot = Rect.fromLTRB(38, 10, size.width - 12, size.height - 23);
    if (plot.width <= 0 || plot.height <= 0) return;
    double x(int day) => plot.left + plot.width * day / v55Equity.last.$1;
    double y(num rupees) =>
        plot.bottom - plot.height * (rupees - 90000) / 230000;
    void label(String text, double left, double top) {
      final p = TextPainter(
        text: TextSpan(
          text: text,
          style: TextStyle(color: ink, fontSize: 10),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      p.paint(canvas, Offset(left, top));
      p.dispose();
    }

    final rule = Paint()
      ..color = grid
      ..strokeWidth = .8;
    for (final level in [100000, 200000, 300000]) {
      final yy = y(level);
      canvas.drawLine(Offset(plot.left, yy), Offset(plot.right, yy), rule);
      label('\u20b9' + (level ~/ 100000).toString() + 'L', 3, yy - 6);
    }
    final curve = Path();
    for (var i = 0; i < v55Equity.length; i++) {
      final (day, paise) = v55Equity[i];
      if (i == 0) {
        curve.moveTo(x(day), y(paise / 100));
      } else {
        curve.lineTo(x(day), y(paise / 100));
      }
    }
    final fill = Path.from(curve)
      ..lineTo(plot.right, plot.bottom)
      ..lineTo(plot.left, plot.bottom)
      ..close();
    canvas.save();
    canvas.clipRect(plot.inflate(1));
    canvas.drawPath(
      fill,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [accent.withAlpha(82), accent.withAlpha(3)],
        ).createShader(plot),
    );
    canvas.drawPath(
      curve,
      Paint()
        ..color = accent
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.8
        ..strokeJoin = StrokeJoin.round,
    );
    canvas.restore();
    canvas.drawCircle(
      Offset(plot.right, y(v55Equity.last.$2 / 100)),
      3.5,
      Paint()..color = accent,
    );
    for (final year
        in (plot.width >= 375
            ? [2022, 2023, 2024, 2025, 2026]
            : [2022, 2024, 2026])) {
      final day = year == 2022
          ? 0
          : DateTime.utc(year).difference(DateTime.utc(2022, 1, 3)).inDays;
      label('$year', x(day), plot.bottom + 7);
    }
  }

  @override
  bool shouldRepaint(covariant _Plot oldDelegate) =>
      ink != oldDelegate.ink ||
      grid != oldDelegate.grid ||
      accent != oldDelegate.accent;
}
