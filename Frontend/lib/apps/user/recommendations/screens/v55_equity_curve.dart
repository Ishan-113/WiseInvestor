import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

class V55EquityCurve extends StatelessWidget {
  const V55EquityCurve({
    super.key,
    required this.points,
    this.start = '2022-01-03',
  });
  final List<(int, int)> points;
  final String start;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (points.length < 2) return const Text('Not enough equity observations.');
    return LayoutBuilder(
      builder: (_, box) => Semantics(
        image: true,
        label: 'Historical simulated equity in INR after modeled costs.',
        child: SizedBox(
          key: const Key('v55-equity-curve'),
          width: double.infinity,
          height: box.maxWidth < 440 ? 150 : 205,
          child: CustomPaint(
            painter: _Plot(
              points,
              DateTime.tryParse(start) ?? DateTime.utc(2022, 1, 3),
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
  const _Plot(this.points, this.start, this.ink, this.grid, this.accent);
  final List<(int, int)> points;
  final DateTime start;
  final Color ink, grid, accent;

  @override
  void paint(Canvas canvas, Size size) {
    final plot = Rect.fromLTRB(9, 10, size.width - 49, size.height - 25);
    if (plot.width <= 0 || plot.height <= 0) return;
    final values = points.map((p) => p.$2 / 100).toList();
    final minValue = values.reduce(math.min);
    final maxValue = values.reduce(math.max);
    final interval = math.max(
      1000.0,
      math
          .pow(
            10,
            (math.log(math.max(1000.0, (maxValue - minValue) / 4)) / math.ln10)
                .floor(),
          )
          .toDouble(),
    );
    final rawStep = (maxValue - minValue) / 4;
    final step = rawStep / interval >= 7.5
        ? interval * 10
        : rawStep / interval >= 3.5
        ? interval * 5
        : rawStep / interval >= 1.5
        ? interval * 2
        : interval;
    final pad = math.max(step * .12, (maxValue - minValue) * .04);
    final low = minValue - pad;
    final high = maxValue + pad;
    final first = points.first.$1, last = points.last.$1;
    double x(int day) =>
        plot.left + plot.width * (day - first) / math.max(1, last - first);
    double y(num v) => plot.bottom - plot.height * (v - low) / (high - low);
    void label(String text, double left, double top, {bool center = false}) {
      final p = TextPainter(
        text: TextSpan(
          text: text,
          style: TextStyle(color: ink, fontSize: 10),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      final dx = (center ? left - p.width / 2 : left)
          .clamp(0.0, math.max(0.0, size.width - p.width))
          .toDouble();
      p.paint(canvas, Offset(dx, top));
      p.dispose();
    }

    final rule = Paint()
      ..color = grid.withAlpha(125)
      ..strokeWidth = .7;
    for (
      double value = (low / step).ceil() * step;
      value <= high;
      value += step
    ) {
      final yy = y(value);
      canvas.drawLine(Offset(plot.left, yy), Offset(plot.right, yy), rule);
      label(
        value >= 100000
            ? '${(value / 100000).toStringAsFixed(value % 100000 == 0 ? 0 : 1)}L'
            : '${(value / 1000).toStringAsFixed(0)}k',
        plot.right + 5,
        yy - 6,
      );
    }
    final curve = Path()..moveTo(x(first), y(values.first));
    for (var i = 1; i < points.length; i++) {
      curve.lineTo(x(points[i].$1), y(values[i]));
    }
    final area = Path.from(curve)
      ..lineTo(x(last), plot.bottom)
      ..lineTo(x(first), plot.bottom)
      ..close();
    canvas.save();
    canvas.clipRect(plot.inflate(1));
    canvas.drawPath(
      area,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [accent.withAlpha(68), accent.withAlpha(3)],
        ).createShader(plot),
    );
    canvas.drawPath(
      curve,
      Paint()
        ..color = accent
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.6
        ..strokeJoin = StrokeJoin.round
        ..strokeCap = StrokeCap.round,
    );
    canvas.restore();
    canvas.drawCircle(
      Offset(x(last), y(values.last)),
      3,
      Paint()..color = accent,
    );
    final years = plot.width > 380 ? 5 : 3;
    for (var i = 0; i < years; i++) {
      final day = (first + (last - first) * i / (years - 1)).round();
      final date = start.add(Duration(days: day));
      label('${date.year}', x(day), plot.bottom + 8, center: true);
    }
  }

  @override
  bool shouldRepaint(covariant _Plot old) =>
      old.points != points ||
      old.start != start ||
      old.ink != ink ||
      old.grid != grid ||
      old.accent != accent;
}
