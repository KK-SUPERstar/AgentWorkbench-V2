import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../../core/api_client.dart';
import '../theme.dart';
import '../widgets.dart';

/// Error card with the Qt version's information hierarchy: Chinese summary,
/// causes, suggestions, raw error, retry (with Retry-After countdown), continue,
/// view logs and copy.
class ErrorCard extends StatefulWidget {
  const ErrorCard({
    super.key,
    required this.payload,
    required this.sessionId,
    required this.api,
    required this.onRetry,
    required this.onContinue,
  });

  final Map<String, dynamic> payload;
  final String sessionId;
  final ApiClient? api;
  final VoidCallback onRetry;
  final VoidCallback onContinue;

  @override
  State<ErrorCard> createState() => _ErrorCardState();
}

class _ErrorCardState extends State<ErrorCard> {
  bool _showRaw = false;
  Timer? _countdown;
  int _retryAfter = 0;

  @override
  void initState() {
    super.initState();
    _retryAfter = _parseRetryAfter();
    if (_retryAfter > 0) {
      _countdown = Timer.periodic(const Duration(seconds: 1), (timer) {
        if (!mounted) return;
        setState(() => _retryAfter = (_retryAfter - 1).clamp(0, 86400));
        if (_retryAfter <= 0) timer.cancel();
      });
    }
  }

  @override
  void dispose() {
    _countdown?.cancel();
    super.dispose();
  }

  int _parseRetryAfter() {
    final direct = widget.payload['retry_after_seconds'];
    if (direct is int) return direct;
    final text = '${widget.payload['message_raw'] ?? ''}';
    final match = RegExp(r'retry after (\d+)', caseSensitive: false).firstMatch(text);
    if (match != null) return int.tryParse(match.group(1) ?? '') ?? 0;
    return 0;
  }

  String _bullets(Object? value) {
    if (value is List) return value.map((e) => '· $e').join('\n');
    return '';
  }

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final payload = widget.payload;
    final title = payload['title_zh'] as String? ?? payload['category'] as String? ?? '执行失败';
    final retryable = payload['retryable'] != false && payload['partial_text_saved'] != true;
    final causes = _bullets(payload['causes_zh']);
    final suggestions = _bullets(payload['suggestions_zh']);
    return Container(
      margin: const EdgeInsets.only(top: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: colors.danger.withValues(alpha: 0.06),
        borderRadius: BorderRadius.circular(9),
        border: Border.all(color: colors.danger.withValues(alpha: 0.35)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.error_outline, size: 16, color: colors.danger),
              const SizedBox(width: 7),
              Expanded(
                child: Text(title, style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: colors.danger)),
              ),
              Pill(label: payload['category'] as String? ?? 'unknown', tone: Tone.error),
              if (payload['http_status'] != null) ...[
                const SizedBox(width: 6),
                Pill(label: 'HTTP ${payload['http_status']}', tone: Tone.idle),
              ],
            ],
          ),
          if ((payload['explanation_zh'] as String? ?? '').isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(payload['explanation_zh'] as String,
                  style: TextStyle(fontSize: 11, height: 1.5, color: colors.text2)),
            ),
          if (causes.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text('可能原因\n$causes', style: TextStyle(fontSize: 10.5, height: 1.5, color: colors.text2)),
            ),
          if (suggestions.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text('建议\n$suggestions', style: TextStyle(fontSize: 10.5, height: 1.5, color: colors.text2)),
            ),
          if (payload['partial_text_saved'] == true)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                '本轮已保存部分输出（${payload['partial_chars'] ?? 0} 字），自动重试会追加新内容。',
                style: TextStyle(fontSize: 10, color: colors.warning),
              ),
            ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: [
              FilledButton(
                onPressed: retryable && _retryAfter == 0 ? widget.onRetry : null,
                child: Text(_retryAfter > 0 ? '重试（$_retryAfter s）' : '重试', style: const TextStyle(fontSize: 11)),
              ),
              OutlinedButton(onPressed: widget.onContinue, child: const Text('继续（新请求）', style: TextStyle(fontSize: 11))),
              OutlinedButton(onPressed: _openLogs, child: const Text('查看日志', style: TextStyle(fontSize: 11))),
              TextButton(
                onPressed: () async {
                  await Clipboard.setData(ClipboardData(text: _fullText()));
                  if (context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('已复制错误详情'), duration: Duration(seconds: 2)),
                    );
                  }
                },
                child: const Text('复制', style: TextStyle(fontSize: 11)),
              ),
              TextButton(
                onPressed: () => setState(() => _showRaw = !_showRaw),
                child: Text(_showRaw ? '收起原始错误' : '原始错误', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
          if (_showRaw)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.only(top: 8),
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(color: colors.canvas, borderRadius: BorderRadius.circular(6)),
              child: SelectableText(
                _fullText(),
                style: TextStyle(fontSize: 9.5, height: 1.4, fontFamily: 'Consolas', color: colors.text3),
              ),
            ),
        ],
      ),
    );
  }

  Future<void> _openLogs() async {
    final api = widget.api;
    const categories = ['comm', 'agent', 'tool', 'crash'];
    final rows = <String, List<String>>{};
    if (api == null) {
      for (final category in categories) {
        rows[category] = ['(后端 API 不可用，无法读取日志)'];
      }
    } else {
      for (final category in categories) {
        try {
          final data = await api.logs(category, limit: 200);
          final items = (data['items'] as List? ?? const []);
          rows[category] = items
              .whereType<Map>()
              .where((row) => '${row['session_id'] ?? ''}' == widget.sessionId)
              .map((row) => _line(row))
              .toList();
          if (rows[category]!.isEmpty) {
            rows[category] = items.take(20).map((row) => _line(row as Map)).toList();
          }
        } catch (error) {
          rows[category] = ['读取失败：$error'];
        }
      }
    }
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        final colors = Palette.of(dialogContext);
        return AlertDialog(
          backgroundColor: colors.surface,
          title: Text('日志 · session=${widget.sessionId}', style: TextStyle(fontSize: 13, color: colors.text)),
          content: SizedBox(
            width: 760,
            height: 440,
            child: ListView(
              children: [
                for (final category in categories)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('$category（${rows[category]!.length}）',
                            style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: colors.text2)),
                        const SizedBox(height: 3),
                        SelectableText(
                          rows[category]!.join('\n'),
                          style: TextStyle(fontSize: 9, fontFamily: 'Consolas', color: colors.text3),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(dialogContext).pop(), child: const Text('关闭')),
          ],
        );
      },
    );
  }

  String _line(Map row) {
    return '${row['ts'] ?? ''} ${row['event'] ?? ''} '
        'trace=${row['trace_id'] ?? '-'} ${row['path'] ?? ''} ${row['status'] ?? ''}';
  }

  String _fullText() {
    final payload = widget.payload;
    final buffer = StringBuffer()
      ..writeln('category: ${payload['category']}')
      ..writeln('code: ${payload['code']}')
      ..writeln('http_status: ${payload['http_status']}')
      ..writeln('provider: ${payload['provider']} model: ${payload['model']}')
      ..writeln('session: ${payload['session_id']} turn: ${payload['turn_id']}')
      ..writeln('exception: ${payload['exception_type']}')
      ..writeln('message: ${payload['message_raw']}');
    final chain = payload['chain'];
    if (chain is List && chain.isNotEmpty) {
      buffer.writeln('chain:');
      for (final item in chain) {
        buffer.writeln('  $item');
      }
    }
    final stack = payload['traceback_text'] as String? ?? '';
    if (stack.isNotEmpty) {
      buffer
        ..writeln('traceback:')
        ..writeln(stack);
    }
    return buffer.toString();
  }
}