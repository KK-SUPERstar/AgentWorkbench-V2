import 'package:material_ui/material_ui.dart';

import '../core/app_store.dart';
import '../core/backend_supervisor.dart';
import 'theme.dart';

/// Legacy `app.py` splash window: covers the shell until the backend handshake
/// completes, so the first frame users see is never an empty layout. It
/// disappears exactly when `AppStore.api` becomes non-null, the same signal the
/// acceptance scripts read from `ui_ready.json`.
class BootSplash extends StatelessWidget {
  const BootSplash({super.key, required this.store});

  final AppStore store;

  @override
  Widget build(BuildContext context) {
    final colors = Palette.of(context);
    final status = switch (store.backendStatus) {
      BackendStatus.stopped => store.t('后端未启动', 'Backend stopped'),
      BackendStatus.starting => store.t('正在启动后端…', 'Starting backend…'),
      BackendStatus.ready => store.t('就绪', 'Ready'),
      BackendStatus.degraded => store.t('后端连接异常', 'Backend degraded'),
      BackendStatus.failed => store.t('后端启动失败', 'Backend failed to start'),
      BackendStatus.stopping => store.t('正在关闭后端…', 'Stopping backend…'),
    };
    return Material(
      color: colors.canvas,
      child: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 56,
              height: 56,
              decoration: BoxDecoration(
                color: colors.surface2,
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: colors.lineSoft),
              ),
              alignment: Alignment.center,
              child: Text(
                'A',
                style: TextStyle(fontSize: 26, fontWeight: FontWeight.w700, color: colors.lime),
              ),
            ),
            const SizedBox(height: 16),
            Text(
              'AgentWorkbench',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: colors.text),
            ),
            const SizedBox(height: 6),
            Text(status, style: TextStyle(fontSize: 11, color: colors.text3)),
            if (store.backendDetail.isNotEmpty) ...[
              const SizedBox(height: 4),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Text(
                  store.backendDetail,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  textAlign: TextAlign.center,
                  style: TextStyle(fontSize: 9.5, color: colors.text3),
                ),
              ),
            ],
            const SizedBox(height: 18),
            SizedBox(
              width: 200,
              child: LinearProgressIndicator(
                minHeight: 3,
                backgroundColor: colors.lineSoft,
                valueColor: AlwaysStoppedAnimation<Color>(colors.lime),
              ),
            ),
          ],
        ),
      ),
    );
  }
}