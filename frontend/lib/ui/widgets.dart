import 'package:flutter/material.dart';

import 'theme.dart';

class Pill extends StatelessWidget {
  const Pill({super.key, required this.label, this.tone = Tone.idle, this.icon});

  final String label;
  final Tone tone;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final color = switch (tone) {
      Tone.live => colors.success,
      Tone.warn => colors.warning,
      Tone.error => colors.danger,
      Tone.brand => colors.primary,
      Tone.idle => colors.text3,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.35)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 11, color: color),
            const SizedBox(width: 4),
          ],
          Text(label, style: TextStyle(fontSize: 10, color: color, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}

enum Tone { idle, live, warn, error, brand }

class Dot extends StatelessWidget {
  const Dot({super.key, required this.tone, this.size = 6});

  final Tone tone;
  final double size;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final color = switch (tone) {
      Tone.live => colors.success,
      Tone.warn => colors.warning,
      Tone.error => colors.danger,
      Tone.brand => colors.primary,
      Tone.idle => colors.text3,
    };
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: color, shape: BoxShape.circle),
    );
  }
}

class SurfaceCard extends StatelessWidget {
  const SurfaceCard({super.key, required this.child, this.padding = const EdgeInsets.all(14), this.raised = false});

  final Widget child;
  final EdgeInsets padding;
  final bool raised;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Container(
      padding: padding,
      decoration: BoxDecoration(
        color: raised ? colors.surface2 : colors.surface,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: colors.lineSoft),
      ),
      child: child,
    );
  }
}

class SectionHeader extends StatelessWidget {
  const SectionHeader({super.key, required this.title, this.subtitle, this.trailing});

  final String title;
  final String? subtitle;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        Text(title, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: colors.text)),
        if (subtitle != null) ...[
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              subtitle!,
              style: TextStyle(fontSize: 11, color: colors.text3),
              overflow: TextOverflow.ellipsis,
            ),
          ),
        ] else
          const Spacer(),
        if (trailing != null) trailing!,
      ],
    );
  }
}

class RailButton extends StatelessWidget {
  const RailButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.selected,
    required this.onTap,
  });

  final IconData icon;
  final String tooltip;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Tooltip(
      message: tooltip,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(9),
        child: Container(
          width: 40,
          height: 40,
          decoration: BoxDecoration(
            color: selected ? colors.surface3 : Colors.transparent,
            borderRadius: BorderRadius.circular(9),
            border: Border.all(color: selected ? colors.line : Colors.transparent),
          ),
          child: Icon(icon, size: 19, color: selected ? colors.text : colors.text3),
        ),
      ),
    );
  }
}

class StatCard extends StatelessWidget {
  const StatCard({super.key, required this.label, required this.value, this.hint = '', this.tone = Tone.idle});

  final String label;
  final String value;
  final String hint;
  final Tone tone;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final color = switch (tone) {
      Tone.live => colors.success,
      Tone.warn => colors.warning,
      Tone.error => colors.danger,
      Tone.brand => colors.primary,
      Tone.idle => colors.text2,
    };
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: TextStyle(fontSize: 10, color: colors.text3, letterSpacing: 0.3)),
          const SizedBox(height: 6),
          Text(value, style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700, color: color)),
          if (hint.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(hint, style: TextStyle(fontSize: 9.5, color: colors.text3), maxLines: 1, overflow: TextOverflow.ellipsis),
          ],
        ],
      ),
    );
  }
}

class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.title, this.detail});

  final IconData icon;
  final String title;
  final String? detail;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 34, color: colors.text3),
          const SizedBox(height: 10),
          Text(title, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: colors.text2)),
          if (detail != null) ...[
            const SizedBox(height: 5),
            Text(detail!, style: TextStyle(fontSize: 11, color: colors.text3), textAlign: TextAlign.center),
          ],
        ],
      ),
    );
  }
}

class StatusBanner extends StatelessWidget {
  const StatusBanner({super.key, required this.title, required this.detail, required this.onRetry});

  final String title;
  final String detail;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: colors.danger.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: colors.danger.withValues(alpha: 0.35)),
      ),
      child: Row(
        children: [
          Icon(Icons.warning_amber_rounded, size: 16, color: colors.danger),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: colors.danger)),
                if (detail.isNotEmpty)
                  Text(detail, style: TextStyle(fontSize: 10, color: colors.text3), maxLines: 2, overflow: TextOverflow.ellipsis),
              ],
            ),
          ),
          TextButton(onPressed: onRetry, child: const Text('重启后端')),
        ],
      ),
    );
  }
}

String relativeTime(String? iso) {
  if (iso == null || iso.isEmpty) return '';
  final parsed = DateTime.tryParse(iso);
  if (parsed == null) return '';
  final diff = DateTime.now().toUtc().difference(parsed.toUtc());
  if (diff.inMinutes < 1) return '刚刚';
  if (diff.inMinutes < 60) return '${diff.inMinutes} 分钟前';
  if (diff.inHours < 24) return '${diff.inHours} 小时前';
  return '${diff.inDays} 天前';
}

String routeLabel(String adapterType) => switch (adapterType) {
      'codex' => 'Native',
      'web_playwright' => 'Web',
      'a2a' => 'A2A',
      _ => 'API',
    };

Tone statusTone(String status) => switch (status) {
      'running' || 'queued' || 'tool' => Tone.live,
      'failed' || 'paused' => Tone.warn,
      'ended' || 'cancelled' => Tone.error,
      _ => Tone.idle,
    };